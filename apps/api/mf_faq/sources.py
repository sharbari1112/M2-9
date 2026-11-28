from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from mf_faq.schemes import ALLOWED_URLS, SCHEME_BY_ID, SCHEMES


@dataclass(frozen=True)
class SourceEntry:
    scheme_id: str
    scheme_name: str
    url: str
    expected_fact_types: tuple[str, ...]


class SourceRegistryError(ValueError):
    """Raised when sources.yaml fails allowlist / consistency checks."""


def load_sources(path: Path) -> list[SourceEntry]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "schemes" not in raw:
        raise SourceRegistryError("sources.yaml must contain a top-level 'schemes' list")

    entries: list[SourceEntry] = []
    seen_urls: set[str] = set()
    seen_ids: set[str] = set()

    for item in raw["schemes"]:
        entry = _parse_entry(item)
        if entry.url not in ALLOWED_URLS:
            raise SourceRegistryError(
                f"URL not in locked Groww allowlist: {entry.url}"
            )
        if entry.url in seen_urls:
            raise SourceRegistryError(f"Duplicate URL in sources.yaml: {entry.url}")
        if entry.scheme_id in seen_ids:
            raise SourceRegistryError(f"Duplicate scheme_id: {entry.scheme_id}")
        if entry.scheme_id not in SCHEME_BY_ID:
            raise SourceRegistryError(f"Unknown scheme_id: {entry.scheme_id}")
        canonical = SCHEME_BY_ID[entry.scheme_id]
        if entry.url != canonical.url:
            raise SourceRegistryError(
                f"scheme_id {entry.scheme_id} must bind to {canonical.url}, got {entry.url}"
            )
        seen_urls.add(entry.url)
        seen_ids.add(entry.scheme_id)
        entries.append(entry)

    if len(entries) != len(SCHEMES):
        raise SourceRegistryError(
            f"Expected exactly {len(SCHEMES)} Groww sources, got {len(entries)}"
        )
    if seen_urls != set(ALLOWED_URLS):
        missing = ALLOWED_URLS - seen_urls
        raise SourceRegistryError(f"Missing allowlisted URLs: {sorted(missing)}")

    return entries


def _parse_entry(item: Any) -> SourceEntry:
    if not isinstance(item, dict):
        raise SourceRegistryError("Each scheme entry must be a mapping")
    try:
        return SourceEntry(
            scheme_id=str(item["scheme_id"]),
            scheme_name=str(item["scheme_name"]),
            url=str(item["url"]).rstrip("/"),
            expected_fact_types=tuple(item.get("expected_fact_types") or ()),
        )
    except KeyError as exc:
        raise SourceRegistryError(f"Missing required field: {exc}") from exc


def assert_url_allowed(url: str) -> None:
    normalized = url.rstrip("/")
    if normalized not in ALLOWED_URLS:
        raise SourceRegistryError(f"URL not allowlisted: {url}")
