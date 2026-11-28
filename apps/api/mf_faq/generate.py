from __future__ import annotations

import re
from typing import Protocol

from mf_faq.config import Settings, get_settings
from mf_faq.models import RetrievedChunk
from mf_faq.observability import log_event
from mf_faq.rate_limit import get_groq_budget

SYSTEM_PROMPT = """You are a facts-only mutual fund FAQ assistant for five HDFC Direct Growth schemes.
Rules you MUST follow:
1. Use ONLY the provided context chunks. Do not invent numbers, dates, or processes.
2. Answer in at most 3 short sentences.
3. Do not give investment advice, recommendations, comparisons, or performance calculations.
4. Do not include URLs in your answer text (citation is added separately).
5. If the context is insufficient, reply exactly: INSUFFICIENT_DATA
6. Stay objective and concise."""

# Keep completions small so free-tier TPM (8K) is not burned by long drafts.
_MAX_COMPLETION_TOKENS = 220


class Generator(Protocol):
    def __call__(self, query: str, chunks: list[RetrievedChunk]) -> str: ...


def generate_answer(
    query: str,
    chunks: list[RetrievedChunk],
    *,
    settings: Settings | None = None,
    strict: bool = False,
) -> str:
    """Generate a facts-only answer via Groq, with extractive fallback if no API key."""
    settings = settings or get_settings()
    if not chunks:
        return "INSUFFICIENT_DATA"
    if settings.groq_api_key and settings.groq_api_key.strip():
        return _generate_with_groq(query, chunks, settings=settings, strict=strict)
    log_event(
        "groq_skipped",
        reason="missing_api_key",
        fallback="extractive",
        hint="Set GROQ_API_KEY in the repo-root .env and restart the API",
    )
    return extractive_answer(query, chunks)


def extractive_answer(query: str, chunks: list[RetrievedChunk]) -> str:
    """Deterministic answer from top chunk text (used when Groq is unavailable)."""
    del query  # query already shaped retrieval
    primary = chunks[0].text.strip()
    sentences = _split_sentences(primary)
    body = " ".join(sentences[:3]).strip()
    return body or "INSUFFICIENT_DATA"


def estimate_chat_tokens(query: str, chunks: list[RetrievedChunk], *, strict: bool) -> int:
    """Rough token estimate for budget gating (chars/4 + completion headroom)."""
    context = _format_context(chunks)
    user_prompt = _user_prompt(query, context, strict=strict)
    char_count = len(SYSTEM_PROMPT) + len(user_prompt)
    prompt_tokens = max(1, char_count // 4)
    # gpt-oss may emit reasoning tokens; pad completion budget.
    return prompt_tokens + _MAX_COMPLETION_TOKENS + 256


def _generate_with_groq(
    query: str,
    chunks: list[RetrievedChunk],
    *,
    settings: Settings,
    strict: bool,
) -> str:
    from openai import OpenAI
    from openai import APIStatusError, RateLimitError

    budget = get_groq_budget(
        rpm=settings.groq_rpm,
        rpd=settings.groq_rpd,
        tpm=settings.groq_tpm,
        tpd=settings.groq_tpd,
    )
    estimated = estimate_chat_tokens(query, chunks, strict=strict)
    decision = budget.try_acquire(estimated)
    if not decision.allowed:
        log_event(
            "groq_budget_blocked",
            reason=decision.reason,
            estimated_tokens=estimated,
            **budget.snapshot(),
        )
        return extractive_answer(query, chunks)

    client = OpenAI(
        api_key=settings.groq_api_key,
        base_url=settings.groq_base_url,
    )
    context = _format_context(chunks)
    user_prompt = _user_prompt(query, context, strict=strict)

    try:
        completion = client.chat.completions.create(
            model=settings.groq_model,
            temperature=0,
            max_tokens=_MAX_COMPLETION_TOKENS,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        )
    except (RateLimitError, APIStatusError) as exc:
        status = getattr(exc, "status_code", None)
        budget.commit(0)
        log_event(
            "groq_api_error",
            status_code=status,
            error_type=type(exc).__name__,
            fallback="extractive",
        )
        if status == 429 or isinstance(exc, RateLimitError):
            return extractive_answer(query, chunks)
        # Other API failures → extractive rather than crashing the chat path
        return extractive_answer(query, chunks)
    except Exception as exc:  # noqa: BLE001 — never fail closed on LLM path
        budget.release()
        log_event(
            "groq_api_error",
            error_type=type(exc).__name__,
            fallback="extractive",
        )
        return extractive_answer(query, chunks)

    usage = getattr(completion, "usage", None)
    actual = 0
    if usage is not None:
        actual = int(getattr(usage, "total_tokens", 0) or 0)
        if actual <= 0:
            prompt_t = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion_t = int(getattr(usage, "completion_tokens", 0) or 0)
            actual = prompt_t + completion_t
    if actual <= 0:
        actual = estimated
    budget.commit(actual)
    log_event(
        "groq_completion",
        model=settings.groq_model,
        tokens=actual,
        **{k: v for k, v in budget.snapshot().items() if k.endswith("_used")},
    )

    content = (completion.choices[0].message.content or "").strip()
    return content or "INSUFFICIENT_DATA"


def _user_prompt(query: str, context: str, *, strict: bool) -> str:
    user_prompt = (
        f"Question: {query}\n\nContext:\n{context}\n\n"
        "Write the answer body only (max 3 sentences)."
    )
    if strict:
        user_prompt += (
            " Be stricter: copy figures exactly from context; no advice words;"
            " no URLs; max 3 sentences."
        )
    return user_prompt


def _format_context(chunks: list[RetrievedChunk]) -> str:
    parts: list[str] = []
    for i, chunk in enumerate(chunks, start=1):
        parts.append(
            f"[{i}] scheme={chunk.scheme_name} fact_type={chunk.fact_type}\n"
            f"source={chunk.source_url}\n"
            f"last_updated={chunk.last_updated}\n"
            f"text={chunk.text}"
        )
    return "\n\n".join(parts)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]
