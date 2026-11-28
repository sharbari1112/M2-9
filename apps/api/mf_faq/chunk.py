from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from typing import Any, Iterable

from mf_faq.extract import ExtractedPage


@dataclass
class Chunk:
    chunk_id: str
    text: str
    scheme_id: str
    scheme_name: str
    fact_type: str
    source_url: str
    source_type: str
    source_title: str
    last_updated: str
    fetched_at: str
    content_hash: str

    def metadata(self) -> dict[str, Any]:
        meta = asdict(self)
        meta.pop("text", None)
        return meta

    def to_record(self) -> dict[str, Any]:
        return asdict(self)


def build_chunks(
    page: ExtractedPage,
    *,
    content_hash: str,
    fetched_at: str,
    target_tokens: int = 128,
    overlap_tokens: int = 20,
) -> list[Chunk]:
    """Build fact-atomic chunks; split only if a single fact exceeds target_tokens."""
    chunks: list[Chunk] = []
    for idx, fact in enumerate(page.facts):
        pieces = _split_text(fact.text, target_tokens=target_tokens, overlap_tokens=overlap_tokens)
        for piece_i, piece in enumerate(pieces):
            chunk_id = f"{page.scheme_id}-{fact.fact_type}-{idx:03d}-{piece_i:02d}"
            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    text=piece,
                    scheme_id=page.scheme_id,
                    scheme_name=page.scheme_name,
                    fact_type=fact.fact_type,
                    source_url=page.source_url,
                    source_type="groww_page",
                    source_title=page.source_title,
                    last_updated=page.last_updated,
                    fetched_at=fetched_at,
                    content_hash=content_hash,
                )
            )
    return chunks


def sha256_hex(content: bytes | str) -> str:
    data = content.encode("utf-8") if isinstance(content, str) else content
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _approx_tokens(text: str) -> int:
    # Rough heuristic: ~4 chars per token for English/finance copy
    return max(1, len(text) // 4)


def _split_text(text: str, *, target_tokens: int, overlap_tokens: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if _approx_tokens(text) <= target_tokens:
        return [text]

    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for sentence in sentences:
        st = _approx_tokens(sentence)
        if current and current_tokens + st > target_tokens:
            chunks.append(" ".join(current).strip())
            # overlap: keep trailing sentences approximating overlap_tokens
            overlap: list[str] = []
            ot = 0
            for s in reversed(current):
                ot += _approx_tokens(s)
                overlap.insert(0, s)
                if ot >= overlap_tokens:
                    break
            current = overlap
            current_tokens = sum(_approx_tokens(s) for s in current)
        current.append(sentence)
        current_tokens += st

    if current:
        chunks.append(" ".join(current).strip())
    return [c for c in chunks if c]


def fact_types_present(chunks: Iterable[Chunk]) -> set[str]:
    return {c.fact_type for c in chunks}
