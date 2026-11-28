from __future__ import annotations

import re

from mf_faq.intent import classify_intent
from mf_faq.models import QueryPlan
from mf_faq.pii import scan_pii
from mf_faq.schemes import SCHEME_BY_ID, resolve_scheme

_FACT_TYPE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "expense_ratio",
        re.compile(r"\b(expense\s+ratio|ter|total\s+expense)\b", re.IGNORECASE),
    ),
    ("exit_load", re.compile(r"\bexit\s+load\b", re.IGNORECASE)),
    (
        "sip_min",
        re.compile(
            r"\b(min(imum)?\s+sip|sip\s+min(imum)?|minimum\s+(investment|amount)|min\s+sip)\b",
            re.IGNORECASE,
        ),
    ),
    ("lock_in", re.compile(r"\block[\s-]?in\b", re.IGNORECASE)),
    (
        "riskometer",
        re.compile(r"\b(riskometer|risk\s+(level|category|classification|rating))\b", re.IGNORECASE),
    ),
    ("benchmark", re.compile(r"\bbenchmark\b", re.IGNORECASE)),
    (
        "process",
        re.compile(
            r"\b(how\s+(do|can|to)\s+i|download|statement|capital\s+gains?|process)\b",
            re.IGNORECASE,
        ),
    ),
)


def detect_fact_type(text: str) -> str | None:
    for fact_type, pattern in _FACT_TYPE_PATTERNS:
        if pattern.search(text):
            return fact_type
    return None


def rewrite_query(text: str, *, prior_scheme_id: str | None = None) -> QueryPlan:
    """Resolve scheme_id + fact_type hints and build a retrieval query plan."""
    raw = (text or "").strip()
    pii = scan_pii(raw)
    intent = classify_intent(raw)

    scheme = resolve_scheme(raw)
    if scheme is None and prior_scheme_id and prior_scheme_id in SCHEME_BY_ID:
        scheme = SCHEME_BY_ID[prior_scheme_id]

    fact_type = detect_fact_type(raw)

    notes: list[str] = []
    if pii.detected:
        notes.append("pii_blocked")
    if scheme is None and intent in {"factual_lookup", "process_howto", "performance"}:
        notes.append("scheme_unresolved")

    rewritten_parts: list[str] = []
    if scheme is not None:
        rewritten_parts.append(scheme.scheme_name)
    if fact_type is not None:
        rewritten_parts.append(fact_type.replace("_", " "))
    rewritten_parts.append(raw)
    rewritten = " ".join(rewritten_parts)

    return QueryPlan(
        raw_query=raw,
        intent=intent,
        scheme_id=scheme.scheme_id if scheme else None,
        scheme_name=scheme.scheme_name if scheme else None,
        source_url=scheme.url if scheme else None,
        fact_type=fact_type,
        rewritten_query=rewritten,
        pii_hit=pii.detected,
        notes=notes,
    )
