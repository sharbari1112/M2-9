from __future__ import annotations

from typing import Annotated, Callable

from fastapi import Depends, Header, HTTPException, Request, status

from mf_faq.config import Settings, get_settings
from mf_faq.rate_limit import SlidingWindowRateLimiter
from mf_faq.thread_store import ThreadStore, get_thread_store

AnswerQueryFn = Callable[..., object]

_rate_limiter: SlidingWindowRateLimiter | None = None
_answer_query_override: AnswerQueryFn | None = None


def get_limiter(settings: Settings | None = None) -> SlidingWindowRateLimiter:
    global _rate_limiter
    settings = settings or get_settings()
    if _rate_limiter is None:
        _rate_limiter = SlidingWindowRateLimiter(
            max_requests=settings.rate_limit_requests,
            window_seconds=settings.rate_limit_window_seconds,
        )
    return _rate_limiter


def reset_limiter() -> None:
    global _rate_limiter
    if _rate_limiter is not None:
        _rate_limiter.reset()
    _rate_limiter = None


def set_answer_query_override(fn: AnswerQueryFn | None) -> None:
    """Test hook to inject a fake/stub answer_query."""
    global _answer_query_override
    _answer_query_override = fn


def get_answer_query() -> AnswerQueryFn:
    if _answer_query_override is not None:
        return _answer_query_override
    from mf_faq.rag import answer_query

    return answer_query


def thread_store_dep(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ThreadStore:
    """FastAPI dependency — keeps Settings out of the request body parser."""
    return get_thread_store(settings)


def enforce_rate_limit(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    limiter = get_limiter(settings)
    client = request.client.host if request.client else "unknown"
    if not limiter.allow(client):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again shortly.",
        )


def require_thread(
    thread_id: str,
    store: Annotated[ThreadStore, Depends(thread_store_dep)],
) -> str:
    if store.get_thread(thread_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thread not found: {thread_id}",
        )
    return thread_id


def optional_idempotency_key(
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> str | None:
    if idempotency_key is None:
        return None
    key = idempotency_key.strip()
    return key or None
