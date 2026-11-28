#!/usr/bin/env python3
"""Inspect chunk embeddings stored in the local Chroma collection."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import _bootstrap  # noqa: F401,E402

from mf_faq.config import get_settings
from mf_faq.store import get_collection


def _l2_norm(vec: list[float]) -> float:
    return math.sqrt(sum(x * x for x in vec))


def _preview(vec: list[float], head: int = 6, tail: int = 3) -> str:
    if len(vec) <= head + tail:
        return "[" + ", ".join(f"{x:.5f}" for x in vec) + "]"
    left = ", ".join(f"{x:.5f}" for x in vec[:head])
    right = ", ".join(f"{x:.5f}" for x in vec[-tail:])
    return f"[{left}, …, {right}]"


def run(*, limit: int | None, dump_path: Path | None, full_print: bool) -> int:
    settings = get_settings()
    collection = get_collection(settings, reset=False)
    total = collection.count()
    if total == 0:
        print(
            f"Collection `{settings.chroma_collection}` is empty "
            f"at {settings.vector_db_path}. Run scripts/embed.py first."
        )
        return 1

    result = collection.get(
        include=["documents", "metadatas", "embeddings"],
    )
    ids = result.get("ids") or []
    docs = result.get("documents") or []
    metas = result.get("metadatas") or []
    embeddings = result.get("embeddings")

    # chromadb may return embeddings as numpy arrays / nested sequence
    if embeddings is None:
        print(
            "ERROR: Chroma returned no embeddings. "
            "Re-run scripts/embed.py and try again.",
            file=sys.stderr,
        )
        return 1

    emb_list: list[list[float]] = [list(map(float, row)) for row in embeddings]
    dim = len(emb_list[0]) if emb_list else 0
    n = len(ids)
    show_n = n if limit is None else min(limit, n)

    print("=== Chroma embeddings ===")
    print(f"path:       {settings.vector_db_path}")
    print(f"collection: {settings.chroma_collection}")
    print(f"model:      {settings.embedding_model}")
    print(f"chunks:     {n} (collection.count={total})")
    print(f"dim:        {dim}")
    print()

    records = []
    for i in range(n):
        meta = metas[i] or {}
        vec = emb_list[i]
        record = {
            "id": ids[i],
            "scheme_id": meta.get("scheme_id"),
            "fact_type": meta.get("fact_type"),
            "scheme_name": meta.get("scheme_name"),
            "source_url": meta.get("source_url"),
            "text": docs[i],
            "embedding_dim": len(vec),
            "embedding_l2_norm": round(_l2_norm(vec), 6),
            "embedding": vec,
        }
        records.append(record)

    # Stable order: scheme then fact_type
    records.sort(
        key=lambda r: (str(r["scheme_id"] or ""), str(r["fact_type"] or ""), str(r["id"]))
    )

    for i, rec in enumerate(records[:show_n], start=1):
        print(f"--- {i}/{show_n} ---")
        print(f"id:         {rec['id']}")
        print(f"scheme:     {rec['scheme_id']} ({rec['scheme_name']})")
        print(f"fact_type:  {rec['fact_type']}")
        print(f"source_url: {rec['source_url']}")
        text = rec["text"] or ""
        preview_text = text if len(text) <= 140 else text[:137] + "…"
        print(f"text:       {preview_text}")
        print(f"emb_norm:   {rec['embedding_l2_norm']}")
        if full_print:
            print(f"embedding:  {rec['embedding']}")
        else:
            print(f"embedding:  {_preview(rec['embedding'])}  (len={rec['embedding_dim']})")
        print()

    if limit is not None and n > show_n:
        print(f"… truncated; showing {show_n} of {n}. Pass --limit 0 for all.")

    if dump_path is not None:
        dump_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "collection": settings.chroma_collection,
            "path": str(settings.vector_db_path),
            "model": settings.embedding_model,
            "count": n,
            "dim": dim,
            "chunks": records,
        }
        dump_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Wrote full vectors → {dump_path}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Show chunk embeddings stored in local ChromaDB"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Max chunks to print (0 = all). Default: all.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Print every float in each embedding (very long)",
    )
    parser.add_argument(
        "--dump",
        type=Path,
        default=Path("data/embeddings_dump.json"),
        help="JSON file for full dump (default: data/embeddings_dump.json)",
    )
    parser.add_argument(
        "--no-dump",
        action="store_true",
        help="Do not write a JSON dump file",
    )
    args = parser.parse_args()
    limit = None if args.limit == 0 else args.limit
    dump_path = None if args.no_dump else args.dump
    try:
        return run(limit=limit, dump_path=dump_path, full_print=args.full)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
