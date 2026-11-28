from __future__ import annotations

import json
from pathlib import Path

import pytest

from mf_faq.config import get_settings
from mf_faq.contract import extract_urls, validate_response
from mf_faq.generate import extractive_answer
from mf_faq.rag import answer_query
from mf_faq.schemes import ALLOWED_URLS
from mf_faq.store import get_collection

FIXTURES = Path(__file__).parent / "fixtures" / "golden_qa.json"


@pytest.fixture(scope="module")
def collection():
    settings = get_settings()
    if not Path(settings.vector_db_path).exists():
        pytest.skip("Chroma DB not built — run scripts/embed.py")
    coll = get_collection(settings, reset=False)
    if coll.count() == 0:
        pytest.skip("Chroma collection empty — run scripts/embed.py")
    return coll


def _cases() -> list[dict]:
    return json.loads(FIXTURES.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", _cases(), ids=lambda c: c["id"])
def test_golden_qa_case(case, collection):
    response = answer_query(
        case["question"],
        collection=collection,
        generator=extractive_answer,
    )
    assert response.type == case["expected_type"]
    assert response.citation is not None
    assert response.citation.url == case["expected_citation_url"]
    assert response.citation.url in ALLOWED_URLS
    assert response.footer
    assert response.footer.startswith("Last updated from sources:")
    assert validate_response(response).ok

    for needle in case.get("text_must_include") or []:
        assert needle.lower() in response.text.lower(), (
            f"{case['id']}: expected {needle!r} in {response.text!r}"
        )

    for url in extract_urls(
        " ".join(
            [
                response.text,
                response.footer or "",
                response.citation.url if response.citation else "",
            ]
        )
    ):
        assert url.rstrip("/") in ALLOWED_URLS
