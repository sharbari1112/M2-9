from __future__ import annotations

from mf_faq.compose import compose_answer, compose_refusal
from mf_faq.contract import assert_citation_allowlisted, validate_response
from mf_faq.models import Citation, QueryPlan, Response, RetrievedChunk
from mf_faq.schemes import ALLOWED_URLS


def _chunk(**overrides) -> RetrievedChunk:
    base = dict(
        chunk_id="c1",
        text="The expense ratio (TER) of HDFC Mid Cap Fund - Direct Growth is 0.73%.",
        scheme_id="hdfc-mid-cap-fund-direct-growth",
        scheme_name="HDFC Mid Cap Fund - Direct Growth",
        fact_type="expense_ratio",
        source_url="https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
        source_title="HDFC Mid Cap Fund Direct Growth",
        last_updated="2026-11-25",
        fetched_at="2026-11-26T07:59:14+00:00",
        distance=0.1,
    )
    base.update(overrides)
    return RetrievedChunk(**base)


def test_valid_answer_passes_contract():
    response = Response(
        type="answer",
        text="The TER of HDFC Mid Cap Fund Direct Growth is 0.73%.",
        citation=Citation(
            url="https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
            title="HDFC Mid Cap Fund - Direct Growth",
        ),
        footer="Last updated from sources: 2026-11-25",
    )
    assert validate_response(response).ok


def test_citation_must_be_in_locked_five():
    assert assert_citation_allowlisted(
        "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth"
    )
    assert not assert_citation_allowlisted("https://www.amfiindia.com/investor-corner")
    assert not assert_citation_allowlisted("https://evil.example/fund")


def test_reject_extra_url_in_text():
    response = Response(
        type="answer",
        text="See https://www.amfiindia.com/investor-corner for more.",
        citation=Citation(
            url="https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
            title="Mid Cap",
        ),
        footer="Last updated from sources: 2026-11-25",
    )
    result = validate_response(response)
    assert not result.ok
    assert any(e.startswith("extra_url:") for e in result.errors)


def test_reject_non_allowlisted_citation():
    response = Response(
        type="answer",
        text="The TER is 0.73%.",
        citation=Citation(url="https://www.hdfcfund.com/factsheet.pdf", title="AMC"),
        footer="Last updated from sources: 2026-11-25",
    )
    result = validate_response(response)
    assert not result.ok
    assert "citation_not_allowlisted" in result.errors


def test_performance_redirect_rejects_calculated_returns():
    from mf_faq.contract import contains_calculated_return

    assert contains_calculated_return("The fund returned 12.5% CAGR.")
    bad = Response(
        type="factsheet_redirect",
        text="This fund returned 18% over 5 years.",
        citation=Citation(
            url="https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
            title="Large Cap",
        ),
        footer="Last updated from sources: 2026-11-25",
        intent="performance",
    )
    result = validate_response(bad)
    assert not result.ok
    assert "calculated_return" in result.errors


def test_composer_strips_and_keeps_allowlisted_citation():
    plan = QueryPlan(
        raw_query="What is the expense ratio of HDFC Mid Cap Fund?",
        intent="factual_lookup",
        scheme_id="hdfc-mid-cap-fund-direct-growth",
        scheme_name="HDFC Mid Cap Fund - Direct Growth",
        source_url="https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
        fact_type="expense_ratio",
        rewritten_query="expense ratio",
    )

    def bad_generator(query, chunks):
        return (
            "The TER is 0.73%. See https://www.amfiindia.com/investor-corner "
            "and I recommend you should invest."
        )

    response = compose_answer(plan, [_chunk()], generator=bad_generator)
    assert response.type == "answer"
    assert validate_response(response).ok
    assert response.citation is not None
    assert response.citation.url in ALLOWED_URLS
    assert "amfiindia" not in response.text.lower()
    assert "recommend" not in response.text.lower()


def test_refusal_with_scheme_uses_groww_only():
    plan = QueryPlan(
        raw_query="Should I invest in HDFC Small Cap Fund?",
        intent="advisory",
        scheme_id="hdfc-small-cap-fund-direct-growth",
        scheme_name="HDFC Small Cap Fund - Direct Growth",
        source_url="https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth",
    )
    response = compose_refusal(plan)
    assert response.type == "refusal"
    assert response.citation is not None
    assert response.citation.url in ALLOWED_URLS
    assert validate_response(response).ok
