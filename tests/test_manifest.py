from __future__ import annotations

import json
from pathlib import Path

import pytest

from mf_faq.config import get_settings
from mf_faq.schemes import ALLOWED_URLS, SCHEMES


@pytest.fixture(scope="module")
def manifest():
    path = Path(get_settings().corpus_manifest_path)
    if not path.exists():
        pytest.skip("corpus_manifest.json not built yet — run scripts/ingest.py")
    return json.loads(path.read_text(encoding="utf-8"))


def test_manifest_has_five_schemes_and_urls(manifest):
    sources = manifest["sources"]
    assert len(sources) == 5
    assert {s["scheme_id"] for s in sources} == {s.scheme_id for s in SCHEMES}
    assert {s["source_url"] for s in sources} == set(ALLOWED_URLS)
    for s in sources:
        assert s.get("last_updated")
        assert s.get("fetched_at")
        assert s.get("content_hash", "").startswith("sha256:")
