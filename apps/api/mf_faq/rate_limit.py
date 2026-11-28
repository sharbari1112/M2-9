from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass


class SlidingWindowRateLimiter:
    """Simple in-memory per-key sliding window limiter for demo abuse protection."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    reason: str | None = None


class GroqBudgetLimiter:
    """Client-side budget aligned to Groq free-tier caps for openai/gpt-oss-120b.

    Tracks:
    - RPM / RPD (request counts)
    - TPM / TPD (token counts; input + output)

    Call ``try_acquire(estimated_tokens)`` before the API call, then
    ``commit(actual_tokens)`` or ``release()`` after.
    """

    def __init__(
        self,
        *,
        rpm: int = 30,
        rpd: int = 1000,
        tpm: int = 8000,
        tpd: int = 200_000,
    ):
        self.rpm = rpm
        self.rpd = rpd
        self.tpm = tpm
        self.tpd = tpd
        self._minute_reqs: deque[float] = deque()
        self._day_reqs: deque[float] = deque()
        self._minute_tokens: deque[tuple[float, int]] = deque()
        self._day_tokens: deque[tuple[float, int]] = deque()
        self._reserved_tokens = 0
        self._pending = False
        self._lock = threading.Lock()

    def try_acquire(self, estimated_tokens: int) -> BudgetDecision:
        """Reserve one request + estimated tokens if budget allows."""
        est = max(0, int(estimated_tokens))
        now = time.time()
        with self._lock:
            self._prune(now)
            if self._pending:
                return BudgetDecision(False, "in_flight")

            if len(self._minute_reqs) >= self.rpm:
                return BudgetDecision(False, "rpm")
            if len(self._day_reqs) >= self.rpd:
                return BudgetDecision(False, "rpd")

            minute_tokens = self._sum_tokens(self._minute_tokens) + self._reserved_tokens
            day_tokens = self._sum_tokens(self._day_tokens) + self._reserved_tokens
            if minute_tokens + est > self.tpm:
                return BudgetDecision(False, "tpm")
            if day_tokens + est > self.tpd:
                return BudgetDecision(False, "tpd")

            self._pending = True
            self._reserved_tokens = est
            return BudgetDecision(True)

    def commit(self, actual_tokens: int) -> None:
        """Finalize a successful (or attempted) call with actual token usage."""
        used = max(0, int(actual_tokens))
        now = time.time()
        with self._lock:
            if not self._pending:
                return
            self._minute_reqs.append(now)
            self._day_reqs.append(now)
            if used:
                self._minute_tokens.append((now, used))
                self._day_tokens.append((now, used))
            self._reserved_tokens = 0
            self._pending = False
            self._prune(now)

    def release(self) -> None:
        """Drop a reservation without recording usage (e.g. client error before send)."""
        with self._lock:
            self._reserved_tokens = 0
            self._pending = False

    def reset(self) -> None:
        with self._lock:
            self._minute_reqs.clear()
            self._day_reqs.clear()
            self._minute_tokens.clear()
            self._day_tokens.clear()
            self._reserved_tokens = 0
            self._pending = False

    def snapshot(self) -> dict[str, int]:
        now = time.time()
        with self._lock:
            self._prune(now)
            return {
                "rpm_used": len(self._minute_reqs),
                "rpd_used": len(self._day_reqs),
                "tpm_used": self._sum_tokens(self._minute_tokens) + self._reserved_tokens,
                "tpd_used": self._sum_tokens(self._day_tokens) + self._reserved_tokens,
                "rpm_limit": self.rpm,
                "rpd_limit": self.rpd,
                "tpm_limit": self.tpm,
                "tpd_limit": self.tpd,
            }

    def _prune(self, now: float) -> None:
        minute_cut = now - 60.0
        day_cut = now - 86_400.0
        while self._minute_reqs and self._minute_reqs[0] < minute_cut:
            self._minute_reqs.popleft()
        while self._day_reqs and self._day_reqs[0] < day_cut:
            self._day_reqs.popleft()
        while self._minute_tokens and self._minute_tokens[0][0] < minute_cut:
            self._minute_tokens.popleft()
        while self._day_tokens and self._day_tokens[0][0] < day_cut:
            self._day_tokens.popleft()

    @staticmethod
    def _sum_tokens(entries: deque[tuple[float, int]]) -> int:
        return sum(tokens for _, tokens in entries)


_groq_budget: GroqBudgetLimiter | None = None
_groq_budget_lock = threading.Lock()


def get_groq_budget(
    *,
    rpm: int = 30,
    rpd: int = 1000,
    tpm: int = 8000,
    tpd: int = 200_000,
) -> GroqBudgetLimiter:
    global _groq_budget
    with _groq_budget_lock:
        if _groq_budget is None:
            _groq_budget = GroqBudgetLimiter(rpm=rpm, rpd=rpd, tpm=tpm, tpd=tpd)
        return _groq_budget


def reset_groq_budget() -> None:
    global _groq_budget
    with _groq_budget_lock:
        if _groq_budget is not None:
            _groq_budget.reset()
        _groq_budget = None
