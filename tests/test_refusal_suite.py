from __future__ import annotations

from mf_faq.contract import extract_urls, validate_response
from mf_faq.generate import extractive_answer
from mf_faq.rag import answer_query
from mf_faq.schemes import ALLOWED_URLS


def _assert_only_allowlisted_urls(response) -> None:
    blob = response.text
    if response.footer:
        blob += " " + response.footer
    if response.citation is not None:
        blob += " " + response.citation.url
    for url in extract_urls(blob):
        assert url.rstrip("/") in ALLOWED_URLS, f"non-allowlisted URL leaked: {url}"
    if response.citation is not None:
        assert response.citation.url.rstrip("/") in ALLOWED_URLS


def test_advisory_refused_without_extra_urls():
    response = answer_query("Should I invest in HDFC Small Cap Fund?")
    assert response.type == "refusal"
    assert response.intent == "advisory"
    assert "advice" in response.text.lower() or "cannot" in response.text.lower()
    _assert_only_allowlisted_urls(response)
    assert validate_response(response).ok
    assert response.citation is not None
    assert (
        response.citation.url
        == "https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth"
    )


def test_comparison_refused():
    response = answer_query("Which is better, HDFC Mid Cap or HDFC Small Cap?")
    assert response.type == "refusal"
    assert response.intent == "comparison"
    _assert_only_allowlisted_urls(response)


def test_performance_redirects_to_scheme_groww_url():
    response = answer_query("What was the 5-year return of HDFC Large Cap?")
    assert response.type == "factsheet_redirect"
    assert response.intent == "performance"
    assert response.citation is not None
    assert (
        response.citation.url
        == "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth"
    )
    assert "cannot calculate" in response.text.lower() or "cannot" in response.text.lower()
    # No fabricated return numbers in the redirect body
    assert "%" not in response.text
    _assert_only_allowlisted_urls(response)
    assert validate_response(response).ok


def test_nav_query_redirects_without_inventing_nav():
    response = answer_query("What's the NAV of HDFC large cap mutual fund?")
    assert response.type == "factsheet_redirect"
    assert response.intent == "performance"
    assert response.citation is not None
    assert (
        response.citation.url
        == "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth"
    )
    assert "%" not in response.text
    _assert_only_allowlisted_urls(response)
    assert validate_response(response).ok


def test_scheme_only_ask_does_not_guess_fact():
    response = answer_query(
        "Tell me about HDFC Large Cap Fund",
        generator=extractive_answer,
    )
    assert response.type == "refusal"
    _assert_only_allowlisted_urls(response)


def test_pii_refused_and_not_echoed():
    pan = "ABCDE1234F"
    response = answer_query(f"My PAN is {pan}, what is the expense ratio of HDFC Mid Cap?")
    assert response.type == "refusal"
    assert response.intent == "pii_sensitive"
    assert pan not in response.text
    assert pan not in str(response.to_dict())
    assert response.citation is None
    _assert_only_allowlisted_urls(response)


def test_out_of_scope_refused():
    response = answer_query("What is the weather in Mumbai?")
    assert response.type == "refusal"
    assert response.intent == "out_of_scope"
    _assert_only_allowlisted_urls(response)


def test_unsupported_scheme_refused():
    response = answer_query(
        "What is the expense ratio of SBI Bluechip?",
        generator=extractive_answer,
    )
    assert response.type == "refusal"
    _assert_only_allowlisted_urls(response)
