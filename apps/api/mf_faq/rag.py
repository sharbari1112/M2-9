from __future__ import annotations

from chromadb.api.models.Collection import Collection

from mf_faq.compose import (
    compose_answer,
    compose_performance_redirect,
    compose_refusal,
    insufficient_data_refusal,
)
from mf_faq.config import Settings, get_settings
from mf_faq.contract import assert_citation_allowlisted, validate_response
from mf_faq.models import Response
from mf_faq.observability import log_event
from mf_faq.retrieve import retrieve
from mf_faq.rewrite import rewrite_query


def answer_query(
    text: str,
    *,
    prior_scheme_id: str | None = None,
    collection: Collection | None = None,
    settings: Settings | None = None,
    generator=None,
) -> Response:
    """Online RAG path: guard → rewrite → retrieve → generate → compose.

    Usable without HTTP; P2 wraps this in the chat endpoint.
    """
    settings = settings or get_settings()
    raw = (text or "").strip()
    if not raw:
        return Response(
            type="refusal",
            text="Please ask a facts-only question about one of the five supported HDFC schemes.",
            disclaimer=settings.disclaimer,
            intent="out_of_scope",
        )

    plan = rewrite_query(raw, prior_scheme_id=prior_scheme_id)
    log_event(
        "query_plan",
        intent=plan.intent,
        scheme_id=plan.scheme_id,
        fact_type=plan.fact_type,
        pii_hit=plan.pii_hit,
        notes=",".join(plan.notes) if plan.notes else None,
    )

    if plan.intent == "pii_sensitive":
        response = compose_refusal(plan, settings=settings)
        return _finalize(response)

    if plan.intent in {"advisory", "comparison", "out_of_scope"}:
        response = compose_refusal(plan, settings=settings)
        return _finalize(response)

    if plan.intent == "performance":
        last_updated = None
        if plan.scheme_id:
            # Prefer a retrieved chunk date when available; still no return math.
            chunks = retrieve(plan, collection=collection, settings=settings, top_k=1)
            if chunks:
                last_updated = chunks[0].last_updated
        response = compose_performance_redirect(
            plan, settings=settings, last_updated=last_updated
        )
        return _finalize(response)

    # factual_lookup / process_howto — require a resolved scheme + fact type.
    if plan.scheme_id is None:
        return _finalize(insufficient_data_refusal(plan, settings=settings))

    if plan.fact_type is None:
        # Avoid answering from a near-miss chunk (e.g. unsupported NAV/AUM asks
        # that somehow skipped the performance gate, or vague scheme-only asks).
        return _finalize(insufficient_data_refusal(plan, settings=settings))

    chunks = retrieve(plan, collection=collection, settings=settings)
    if not chunks:
        return _finalize(insufficient_data_refusal(plan, settings=settings))

    response = compose_answer(
        plan,
        chunks,
        settings=settings,
        generator=generator,
    )
    return _finalize(response)


def _finalize(response: Response) -> Response:
    """Defense-in-depth: drop non-allowlisted citations; log outcome."""
    if response.citation is not None and not assert_citation_allowlisted(
        response.citation.url
    ):
        log_event(
            "citation_rejected",
            response_type=response.type,
            intent=response.intent,
        )
        response = Response(
            type="refusal",
            text=(
                "I could not produce a safely cited answer from the locked Groww "
                "scheme list. Please ask about one supported fact for a listed scheme."
            ),
            disclaimer=response.disclaimer,
            intent=response.intent or "out_of_scope",
        )

    check = validate_response(response)
    log_event(
        "query_result",
        response_type=response.type,
        intent=response.intent,
        contract_ok=check.ok,
        contract_errors=",".join(check.errors) if check.errors else None,
        has_citation=response.citation is not None,
    )
    return response
