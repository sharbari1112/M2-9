from __future__ import annotations

import re

from mf_faq.config import Settings, get_settings
from mf_faq.contract import (
    assert_citation_allowlisted,
    contains_advisory_phrase,
    contains_calculated_return,
    extract_urls,
    sentence_count,
    validate_response,
)
from mf_faq.generate import extractive_answer, generate_answer
from mf_faq.models import Citation, QueryPlan, Response, RetrievedChunk
from mf_faq.schemes import SCHEME_BY_ID

_FOOTER_PREFIX = "Last updated from sources:"


def compose_answer(
    plan: QueryPlan,
    chunks: list[RetrievedChunk],
    *,
    settings: Settings | None = None,
    generator=None,
) -> Response:
    """Generate + post-check; one stricter retry then safe fallback."""
    settings = settings or get_settings()
    if not chunks:
        return insufficient_data_refusal(plan, settings=settings)

    gen = generator or generate_answer
    draft = gen(plan.raw_query, chunks)
    if draft.strip() == "INSUFFICIENT_DATA":
        return insufficient_data_refusal(plan, settings=settings)

    response = _build_answer(plan, chunks, draft, settings=settings)
    check = validate_response(response)
    if check.ok:
        return response

    # One retry with stricter generation
    retry_text = gen(plan.raw_query, chunks) if generator else generate_answer(
        plan.raw_query, chunks, settings=settings, strict=True
    )
    if retry_text.strip() == "INSUFFICIENT_DATA":
        return insufficient_data_refusal(plan, settings=settings)

    # Prefer extractive if LLM still fails contract
    if contains_advisory_phrase(retry_text) or sentence_count(retry_text) > settings.max_answer_sentences:
        retry_text = extractive_answer(plan.raw_query, chunks)

    response = _build_answer(plan, chunks, retry_text, settings=settings)
    check = validate_response(response)
    if check.ok:
        return response

    # Safe fallback: extractive body clipped to contract
    safe_text = _clip_sentences(
        extractive_answer(plan.raw_query, chunks), settings.max_answer_sentences
    )
    safe_text = _strip_urls(safe_text)
    response = _build_answer(plan, chunks, safe_text, settings=settings)
    if validate_response(response).ok:
        return response
    return insufficient_data_refusal(plan, settings=settings)


def compose_refusal(
    plan: QueryPlan,
    *,
    settings: Settings | None = None,
) -> Response:
    settings = settings or get_settings()
    intent = plan.intent

    if intent == "pii_sensitive":
        text = (
            "I cannot process personal or financial identifiers such as PAN, Aadhaar, "
            "account numbers, OTPs, emails, or phone numbers. Please ask a facts-only "
            "question without sharing personal details."
        )
        return Response(
            type="refusal",
            text=text,
            disclaimer=settings.disclaimer,
            intent=intent,
        )

    if intent == "comparison":
        text = (
            "I cannot compare or rank funds. I only share objective facts for one "
            "supported HDFC Direct Growth scheme at a time from its Groww page."
        )
    elif intent == "advisory":
        text = (
            "I can only share facts from the supported Groww scheme pages and cannot "
            "provide investment advice or recommendations."
        )
    else:
        text = (
            "That question is outside my facts-only scope for the five supported "
            "HDFC Direct Growth schemes on Groww."
        )

    citation = _scheme_citation(plan)
    footer = None
    if citation is not None and plan.scheme_id:
        # Optional last-updated if we know the scheme; leave None when unknown.
        footer = None

    return Response(
        type="refusal",
        text=text,
        citation=citation,
        footer=footer,
        disclaimer=settings.disclaimer,
        intent=intent,
    )


def compose_performance_redirect(
    plan: QueryPlan,
    *,
    settings: Settings | None = None,
    last_updated: str | None = None,
) -> Response:
    settings = settings or get_settings()
    citation = _scheme_citation(plan)
    if citation is None:
        return Response(
            type="refusal",
            text=(
                "I cannot calculate or compare returns. Please name one of the five "
                "supported HDFC Direct Growth schemes so I can point you to its Groww page."
            ),
            disclaimer=settings.disclaimer,
            intent="performance",
        )

    if not assert_citation_allowlisted(citation.url):
        return Response(
            type="refusal",
            text=(
                "I cannot calculate or compare returns. Please name one of the five "
                "supported HDFC Direct Growth schemes so I can point you to its Groww page."
            ),
            disclaimer=settings.disclaimer,
            intent="performance",
        )

    date = last_updated or "unknown"
    text = (
        "I cannot calculate or compare returns. Please refer to the scheme's "
        "Groww page for published performance figures."
    )
    response = Response(
        type="factsheet_redirect",
        text=text,
        citation=citation,
        footer=f"{_FOOTER_PREFIX} {date}",
        disclaimer=settings.disclaimer,
        intent="performance",
    )
    # Hard guarantee: never ship calculated-looking figures on this path.
    if contains_calculated_return(response.text) or not validate_response(response).ok:
        return Response(
            type="factsheet_redirect",
            text=(
                "I cannot calculate or compare returns. Please open the cited Groww "
                "scheme page for any published performance figures."
            ),
            citation=citation,
            footer=f"{_FOOTER_PREFIX} {date}",
            disclaimer=settings.disclaimer,
            intent="performance",
        )
    return response


def insufficient_data_refusal(
    plan: QueryPlan,
    *,
    settings: Settings | None = None,
) -> Response:
    settings = settings or get_settings()
    if plan.scheme_id is None:
        text = (
            "I could not determine which supported HDFC scheme you mean. "
            "Please name one of the five Direct Growth schemes I cover."
        )
    else:
        text = (
            "I do not have enough grounded facts from the scheme's Groww page "
            "to answer that question confidently."
        )
    return Response(
        type="refusal",
        text=text,
        citation=_scheme_citation(plan),
        disclaimer=settings.disclaimer,
        intent=plan.intent,
    )


def _build_answer(
    plan: QueryPlan,
    chunks: list[RetrievedChunk],
    draft: str,
    *,
    settings: Settings,
) -> Response:
    primary = chunks[0]
    text = _clip_sentences(_strip_urls(draft.strip()), settings.max_answer_sentences)
    # Prefer plan scheme URL; fall back to primary chunk URL (must be allowlisted).
    url = plan.source_url or primary.source_url
    if not assert_citation_allowlisted(url):
        return insufficient_data_refusal(plan, settings=settings)
    title = plan.scheme_name or primary.source_title or primary.scheme_name
    date = primary.last_updated or "unknown"
    return Response(
        type="answer",
        text=text,
        citation=Citation(url=url, title=title),
        footer=f"{_FOOTER_PREFIX} {date}",
        disclaimer=settings.disclaimer,
        intent=plan.intent,
    )


def _scheme_citation(plan: QueryPlan) -> Citation | None:
    if plan.scheme_id and plan.scheme_id in SCHEME_BY_ID:
        scheme = SCHEME_BY_ID[plan.scheme_id]
        return Citation(url=scheme.url, title=scheme.scheme_name)
    if plan.source_url:
        return Citation(
            url=plan.source_url,
            title=plan.scheme_name or plan.source_url,
        )
    return None


def _clip_sentences(text: str, max_sentences: int) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = [p.strip() for p in parts if p.strip()][:max_sentences]
    return " ".join(kept)


def _strip_urls(text: str) -> str:
    cleaned = text
    for url in extract_urls(text):
        cleaned = cleaned.replace(url, "").strip()
    return re.sub(r"\s{2,}", " ", cleaned).strip(" ,;")
