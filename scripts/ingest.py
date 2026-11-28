#!/usr/bin/env python3
"""Fetch the 5 locked Groww pages, extract facts, write raw + chunk records."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

import _bootstrap  # noqa: F401,E402

from mf_faq.chunk import build_chunks, sha256_hex
from mf_faq.config import get_settings
from mf_faq.extract import extract_facts_from_html, facts_to_dict
from mf_faq.sources import load_sources


USER_AGENT = (
    "Mozilla/5.0 (compatible; MF-FAQ-Ingest/0.1; +https://localhost; research)"
)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
def fetch_html(client: httpx.Client, url: str) -> tuple[str, int]:
    resp = client.get(url, follow_redirects=True)
    resp.raise_for_status()
    return resp.text, resp.status_code


def run(*, force: bool = False) -> Path:
    settings = get_settings()
    sources = load_sources(Path(settings.sources_path))
    raw_dir = Path(settings.raw_data_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    chunks_path = Path(settings.chunks_path)
    manifest_path = Path(settings.corpus_manifest_path)

    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    all_chunks: list[dict] = []
    manifest_sources: list[dict] = []

    with httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=45.0,
    ) as client:
        for entry in sources:
            print(f"Fetching {entry.scheme_id} …")
            html, status = fetch_html(client, entry.url)
            content_hash = sha256_hex(html)
            raw_path = raw_dir / f"{entry.scheme_id}.html"
            meta_path = raw_dir / f"{entry.scheme_id}.meta.json"

            if (
                not force
                and meta_path.exists()
                and json.loads(meta_path.read_text(encoding="utf-8")).get("content_hash")
                == content_hash
                and raw_path.exists()
            ):
                print(f"  unchanged ({content_hash[:18]}…), reusing raw HTML")
                html = raw_path.read_text(encoding="utf-8")
                prev_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                page_fetched_at = prev_meta.get("fetched_at", fetched_at)
            else:
                raw_path.write_text(html, encoding="utf-8")
                page_fetched_at = fetched_at
                meta_path.write_text(
                    json.dumps(
                        {
                            "scheme_id": entry.scheme_id,
                            "url": entry.url,
                            "http_status": status,
                            "content_hash": content_hash,
                            "fetched_at": page_fetched_at,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                print(f"  saved {raw_path.name} ({content_hash[:18]}…)")

            page = extract_facts_from_html(
                html,
                scheme_id=entry.scheme_id,
                scheme_name=entry.scheme_name,
                source_url=entry.url,
            )
            facts_path = raw_dir / f"{entry.scheme_id}.facts.json"
            facts_path.write_text(
                json.dumps(facts_to_dict(page), indent=2),
                encoding="utf-8",
            )

            chunks = build_chunks(
                page,
                content_hash=content_hash,
                fetched_at=page_fetched_at,
            )
            print(
                f"  extracted {len(page.facts)} facts → {len(chunks)} chunks "
                f"({sorted({c.fact_type for c in chunks})})"
            )
            all_chunks.extend(c.to_record() for c in chunks)
            manifest_sources.append(
                {
                    "scheme_id": entry.scheme_id,
                    "scheme_name": entry.scheme_name,
                    "source_url": entry.url,
                    "last_updated": page.last_updated,
                    "fetched_at": page_fetched_at,
                    "content_hash": content_hash,
                    "chunk_count": len(chunks),
                    "fact_types": sorted({c.fact_type for c in chunks}),
                }
            )

    with chunks_path.open("w", encoding="utf-8") as fh:
        for record in all_chunks:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": fetched_at,
        "source_count": len(manifest_sources),
        "chunk_count": len(all_chunks),
        "sources": manifest_sources,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote {len(all_chunks)} chunks → {chunks_path}")
    print(f"Manifest → {manifest_path}")
    return chunks_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest locked Groww scheme pages")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-fetch even if content hash matches prior fetch",
    )
    args = parser.parse_args()
    try:
        run(force=args.force)
    except Exception as exc:  # noqa: BLE001 — CLI top-level
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
