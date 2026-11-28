from __future__ import annotations

from pathlib import Path

import pytest

from mf_faq.config import get_settings
from mf_faq.schemes import ALLOWED_URLS
from mf_faq.store import get_collection, query_chunks


@pytest.fixture(scope="module")
def collection():
    settings = get_settings()
    if not Path(settings.vector_db_path).exists():
        pytest.skip("Chroma DB not built — run scripts/embed.py")
    coll = get_collection(settings, reset=False)
    if coll.count() == 0:
        pytest.skip("Chroma collection empty — run scripts/embed.py")
    return coll


@pytest.mark.parametrize(
    "scheme_id,query",
    [
        (
            "hdfc-mid-cap-fund-direct-growth",
            "expense ratio of HDFC Mid Cap Fund Direct Growth",
        ),
        (
            "hdfc-multi-cap-fund-direct-growth",
            "minimum SIP amount for HDFC Multi Cap Fund",
        ),
    ],
)
def test_top_chunk_for_scheme_query(collection, scheme_id, query):
    result = query_chunks(
        collection,
        query,
        n_results=1,
        where={"scheme_id": scheme_id},
    )
    assert result["ids"][0], f"no hits for {scheme_id}"
    meta = result["metadatas"][0][0]
    assert meta["scheme_id"] == scheme_id
    assert meta["source_url"] in ALLOWED_URLS
    assert meta.get("last_updated")
    assert meta.get("fetched_at")
