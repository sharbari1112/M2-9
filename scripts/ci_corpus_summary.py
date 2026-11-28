#!/usr/bin/env python3
"""Emit a GitHub Actions job summary (or stdout) after corpus refresh.

Reads data/corpus_manifest.json and optionally probes Chroma reachability.
No network calls; safe to run with `if: always()` after refresh.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import _bootstrap  # noqa: F401,E402

from mf_faq.config import get_settings


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|")


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def build_summary() -> str:
    settings = get_settings()
    manifest_path = Path(settings.corpus_manifest_path)
    chunks_path = Path(settings.chunks_path)
    lines: list[str] = ["## Corpus refresh summary", ""]

    if not manifest_path.exists():
        lines.append(f"**Status:** missing manifest at `{_rel(manifest_path)}`")
        lines.append("")
        lines.append("Validate / refresh likely failed before writing the manifest.")
        return "\n".join(lines) + "\n"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sources = manifest.get("sources") or []
    chunk_count = manifest.get("chunk_count", "?")
    generated_at = manifest.get("generated_at", "?")

    lines.append(f"- **Generated at:** `{generated_at}`")
    lines.append(f"- **Sources:** {manifest.get('source_count', len(sources))}")
    lines.append(f"- **Chunk count (manifest):** {chunk_count}")
    if chunks_path.exists():
        n_lines = sum(1 for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip())
        lines.append(f"- **Chunk lines (`{_rel(chunks_path)}`):** {n_lines}")
    else:
        lines.append(f"- **Chunks file:** missing (`{_rel(chunks_path)}`)")

    chroma_path = Path(settings.vector_db_path)
    chroma_ok = "no"
    chroma_count: int | str = "n/a"
    if chroma_path.exists():
        try:
            # Avoid loading SentenceTransformer just to read collection.count()
            import chromadb

            client = chromadb.PersistentClient(path=str(chroma_path))
            collection = client.get_collection(settings.chroma_collection)
            chroma_count = collection.count()
            chroma_ok = "yes"
        except Exception as exc:  # noqa: BLE001
            chroma_ok = f"error: {exc}"
    lines.append(f"- **Chroma path:** `{_rel(chroma_path)}` reachable: **{chroma_ok}**")
    lines.append(f"- **Chroma collection size:** {chroma_count}")
    lines.append("")
    lines.append("| Scheme | Last updated | Fetched at | Content hash | Chunks | Fact types |")
    lines.append("| --- | --- | --- | --- | ---: | --- |")
    for src in sources:
        fact_types = ", ".join(src.get("fact_types") or [])
        content_hash = str(src.get("content_hash") or "")
        short_hash = content_hash[:18] + ("…" if len(content_hash) > 18 else "")
        lines.append(
            "| {scheme} | {updated} | {fetched} | `{hash}` | {chunks} | {facts} |".format(
                scheme=_md_escape(str(src.get("scheme_id") or "")),
                updated=_md_escape(str(src.get("last_updated") or "")),
                fetched=_md_escape(str(src.get("fetched_at") or "")),
                hash=_md_escape(short_hash),
                chunks=src.get("chunk_count", ""),
                facts=_md_escape(fact_types),
            )
        )
    lines.append("")
    lines.append(
        "Tracked artifacts: `data/chunks.jsonl`, `data/corpus_manifest.json`. "
        "Chroma snapshot uploaded as workflow artifact `chroma-index`."
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    summary = build_summary()
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(summary)
    sys.stdout.write(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
