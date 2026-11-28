"""Lightweight structured logging — never emit PII or secrets."""

from __future__ import annotations

import json
import logging
from typing import Any

from mf_faq.pii import contains_pii

_LOGGER = logging.getLogger("mf_faq")

# Keys that must never appear in log payloads.
_BLOCKED_KEYS = frozenset(
    {
        "raw_query",
        "query",
        "text",
        "content",
        "message",
        "prompt",
        "api_key",
        "authorization",
        "password",
        "token",
        "pan",
        "aadhaar",
        "otp",
        "email",
        "phone",
    }
)


def configure_logging(*, level: int = logging.INFO) -> None:
    """Idempotent basic config for local / demo runs."""
    if _LOGGER.handlers:
        _LOGGER.setLevel(level)
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    _LOGGER.addHandler(handler)
    _LOGGER.setLevel(level)
    _LOGGER.propagate = False


def log_event(event: str, **fields: Any) -> None:
    """Emit one JSON log line. Drops blocked keys and PII-looking string values."""
    payload: dict[str, Any] = {"event": event}
    for key, value in fields.items():
        if key.lower() in _BLOCKED_KEYS:
            continue
        if isinstance(value, str) and contains_pii(value):
            continue
        if value is not None:
            payload[key] = value
    _LOGGER.info(json.dumps(payload, ensure_ascii=False, default=str))
