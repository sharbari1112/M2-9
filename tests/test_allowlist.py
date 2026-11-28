from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mf_faq.config import REPO_ROOT, get_settings
from mf_faq.schemes import ALLOWED_URLS, SCHEMES
from mf_faq.sources import SourceRegistryError, assert_url_allowed, load_sources


def test_exactly_five_allowlisted_urls():
    assert len(ALLOWED_URLS) == 5
    assert len(SCHEMES) == 5
    assert all(u.startswith("https://groww.in/mutual-funds/") for u in ALLOWED_URLS)


def test_sources_yaml_loads_and_matches_allowlist():
    settings = get_settings()
    entries = load_sources(Path(settings.sources_path))
    assert len(entries) == 5
    assert {e.url for e in entries} == set(ALLOWED_URLS)


def test_reject_non_allowlisted_url():
    with pytest.raises(SourceRegistryError):
        assert_url_allowed("https://www.hdfcfund.com/somewhere")


def test_sources_yaml_rejects_extra_url(tmp_path: Path):
    settings = get_settings()
    raw = yaml.safe_load(Path(settings.sources_path).read_text(encoding="utf-8"))
    raw["schemes"].append(
        {
            "scheme_id": "hdfc-mid-cap-fund-direct-growth",
            "scheme_name": "Extra",
            "url": "https://evil.example/fund",
            "expected_fact_types": ["expense_ratio"],
        }
    )
    bad = tmp_path / "sources.yaml"
    bad.write_text(yaml.dump(raw), encoding="utf-8")
    with pytest.raises(SourceRegistryError):
        load_sources(bad)


def test_repo_layout_exists():
    for rel in (
        "apps/api",
        "apps/web",
        "data/sources.yaml",
        "scripts/ingest.py",
        "scripts/embed.py",
        "scripts/validate_corpus.py",
        "tests",
    ):
        assert (REPO_ROOT / rel).exists(), rel
