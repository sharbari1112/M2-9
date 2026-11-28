#!/usr/bin/env python3
"""Embed ingested chunks into the local Chroma collection."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401,E402

from mf_faq.chunk import Chunk
from mf_faq.config import get_settings
from mf_faq.sources import assert_url_allowed
from mf_faq.store import get_collection, upsert_chunks


def load_chunks(path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            assert_url_allowed(raw["source_url"])
            chunks.append(Chunk(**raw))
    return chunks


def run(*, reset: bool = True) -> int:
    settings = get_settings()
    chunks_path = Path(settings.chunks_path)
    if not chunks_path.exists():
        raise FileNotFoundError(
            f"Missing {chunks_path}. Run scripts/ingest.py first."
        )

    chunks = load_chunks(chunks_path)
    print(f"Loaded {len(chunks)} chunks from {chunks_path}")
    collection = get_collection(settings, reset=reset)
    count = upsert_chunks(collection, chunks)
    print(
        f"Upserted {count} chunks into Chroma "
        f"({settings.vector_db_path} / {settings.chroma_collection})"
    )
    print(f"Collection size: {collection.count()}")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Embed chunks into Chroma")
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Do not delete the existing collection before upsert",
    )
    args = parser.parse_args()
    try:
        run(reset=not args.no_reset)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
