#!/usr/bin/env python3
"""Validate corpus allowlist, required fact coverage, and retrieval smoke."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401,E402

from mf_faq.config import get_settings
from mf_faq.schemes import ALLOWED_URLS, CORE_FACT_TYPES, SCHEMES
from mf_faq.sources import SourceRegistryError, load_sources
from mf_faq.store import get_collection, query_chunks


SMOKE_QUERIES = {
    "hdfc-mid-cap-fund-direct-growth": "What is the expense ratio of HDFC Mid Cap Fund Direct Growth?",
    "hdfc-small-cap-fund-direct-growth": "What is the exit load for HDFC Small Cap Fund?",
    "hdfc-large-cap-fund-direct-growth": "What is the riskometer of HDFC Large Cap Fund?",
    "hdfc-silver-etf-fof-direct-growth": "What is the minimum SIP for HDFC Silver ETF FoF?",
    "hdfc-multi-cap-fund-direct-growth": "What is the benchmark of HDFC Multi Cap Fund?",
}


def validate() -> list[str]:
    settings = get_settings()
    errors: list[str] = []

    # 1) sources.yaml allowlist
    try:
        sources = load_sources(Path(settings.sources_path))
    except SourceRegistryError as exc:
        return [str(exc)]

    # 2) manifest completeness
    manifest_path = Path(settings.corpus_manifest_path)
    if not manifest_path.exists():
        errors.append(f"Missing corpus manifest: {manifest_path}")
        return errors

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sources_meta = manifest.get("sources") or []
    if len(sources_meta) != 5:
        errors.append(f"Manifest must list 5 sources, found {len(sources_meta)}")

    by_id = {s["scheme_id"]: s for s in sources_meta}
    for scheme in SCHEMES:
        entry = by_id.get(scheme.scheme_id)
        if not entry:
            errors.append(f"Manifest missing scheme {scheme.scheme_id}")
            continue
        url = entry.get("source_url")
        if url not in ALLOWED_URLS:
            errors.append(f"Non-allowlisted URL in manifest: {url}")
        if url != scheme.url:
            errors.append(f"Manifest URL mismatch for {scheme.scheme_id}")
        for field in ("last_updated", "fetched_at", "content_hash"):
            if not entry.get(field):
                errors.append(f"Manifest {scheme.scheme_id} missing {field}")
        present = set(entry.get("fact_types") or [])
        missing = CORE_FACT_TYPES - present
        if missing:
            errors.append(
                f"{scheme.scheme_id} missing core fact types: {sorted(missing)}"
            )

    # 3) chunks.jsonl URL lock + metadata
    chunks_path = Path(settings.chunks_path)
    if not chunks_path.exists():
        errors.append(f"Missing chunks file: {chunks_path}")
    else:
        scheme_facts: dict[str, set[str]] = {s.scheme_id: set() for s in SCHEMES}
        with chunks_path.open(encoding="utf-8") as fh:
            for i, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                rec = json.loads(line)
                url = rec.get("source_url")
                if url not in ALLOWED_URLS:
                    errors.append(f"chunks.jsonl line {i}: non-allowlisted URL {url}")
                for field in (
                    "chunk_id",
                    "scheme_id",
                    "fact_type",
                    "last_updated",
                    "fetched_at",
                    "content_hash",
                    "source_title",
                ):
                    if not rec.get(field):
                        errors.append(f"chunks.jsonl line {i}: missing {field}")
                sid = rec.get("scheme_id")
                if sid in scheme_facts:
                    scheme_facts[sid].add(rec.get("fact_type") or "")
        for sid, facts in scheme_facts.items():
            missing = CORE_FACT_TYPES - facts
            if missing:
                errors.append(f"chunks for {sid} missing {sorted(missing)}")

    # 4) Chroma smoke retrieval
    try:
        collection = get_collection(settings, reset=False)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Cannot open Chroma collection: {exc}")
        return errors

    if collection.count() == 0:
        errors.append("Chroma collection is empty — run scripts/embed.py")
        return errors

    for scheme_id, query in SMOKE_QUERIES.items():
        result = query_chunks(
            collection,
            query,
            n_results=1,
            where={"scheme_id": scheme_id},
        )
        ids = (result.get("ids") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        if not ids:
            errors.append(f"Smoke retrieval empty for {scheme_id}")
            continue
        meta = metas[0] if metas else {}
        if meta.get("scheme_id") != scheme_id:
            errors.append(f"Smoke retrieval scheme mismatch for {scheme_id}")
        if meta.get("source_url") not in ALLOWED_URLS:
            errors.append(f"Smoke retrieval bad URL for {scheme_id}: {meta.get('source_url')}")

    # Cross-check sources list length vs registry
    if len(sources) != 5:
        errors.append(f"Registry loaded {len(sources)} sources, expected 5")

    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("VALIDATION FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("VALIDATION PASSED: 5 Groww sources, core facts present, smoke retrieval OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
