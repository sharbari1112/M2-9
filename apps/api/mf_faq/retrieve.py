from __future__ import annotations

from typing import Any

from chromadb.api.models.Collection import Collection

from mf_faq.config import Settings, get_settings
from mf_faq.models import QueryPlan, RetrievedChunk
from mf_faq.schemes import ALLOWED_URLS
from mf_faq.store import get_collection, query_chunks

# Cosine distance (Chroma hnsw:space=cosine): lower is better. ~0 = identical.
DEFAULT_MAX_DISTANCE = 0.55
DEFAULT_TOP_K = 5


def retrieve(
    plan: QueryPlan,
    *,
    collection: Collection | None = None,
    settings: Settings | None = None,
    top_k: int = DEFAULT_TOP_K,
    max_distance: float = DEFAULT_MAX_DISTANCE,
) -> list[RetrievedChunk]:
    """Dense retrieve with optional scheme_id / fact_type metadata filters."""
    settings = settings or get_settings()
    coll = collection or get_collection(settings, reset=False)
    n_results = max(1, min(top_k, 10))
    query_text = plan.rewritten_query or plan.raw_query

    raw = _safe_query(
        coll,
        query_text,
        n_results=n_results,
        where=_build_where(plan.scheme_id, plan.fact_type),
    )
    if raw is None and plan.fact_type:
        # Retry without fact_type if the filter was too strict / empty.
        raw = _safe_query(
            coll,
            query_text,
            n_results=n_results,
            where=_build_where(plan.scheme_id, None),
        )
    if raw is None:
        return []

    chunks = _parse_results(raw)
    chunks = [c for c in chunks if c.source_url in ALLOWED_URLS]
    if plan.scheme_id:
        chunks = [c for c in chunks if c.scheme_id == plan.scheme_id]

    chunks.sort(
        key=lambda c: (
            c.distance if c.distance is not None else 999.0,
            -_date_key(c.last_updated),
            -_date_key(c.fetched_at),
        )
    )

    filtered = [
        c for c in chunks if c.distance is None or c.distance <= max_distance
    ]
    return filtered[:top_k]


def _safe_query(
    collection: Collection,
    query: str,
    *,
    n_results: int,
    where: dict[str, Any] | None,
) -> dict[str, Any] | None:
    try:
        return query_chunks(
            collection,
            query,
            n_results=n_results,
            where=where if where else None,
        )
    except Exception:
        return None


def _build_where(
    scheme_id: str | None, fact_type: str | None
) -> dict[str, Any] | None:
    clauses: list[dict[str, Any]] = []
    if scheme_id:
        clauses.append({"scheme_id": scheme_id})
    if fact_type:
        clauses.append({"fact_type": fact_type})
    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _parse_results(raw: dict[str, Any]) -> list[RetrievedChunk]:
    ids = (raw.get("ids") or [[]])[0]
    docs = (raw.get("documents") or [[]])[0]
    metas = (raw.get("metadatas") or [[]])[0]
    dists = (raw.get("distances") or [[]])[0]
    out: list[RetrievedChunk] = []
    for i, chunk_id in enumerate(ids):
        meta = metas[i] if i < len(metas) else {}
        if not meta:
            continue
        dist = dists[i] if i < len(dists) else None
        out.append(
            RetrievedChunk(
                chunk_id=str(chunk_id),
                text=str(docs[i]) if i < len(docs) else "",
                scheme_id=str(meta.get("scheme_id", "")),
                scheme_name=str(meta.get("scheme_name", "")),
                fact_type=str(meta.get("fact_type", "")),
                source_url=str(meta.get("source_url", "")).rstrip("/"),
                source_title=str(meta.get("source_title", "")),
                last_updated=str(meta.get("last_updated", "")),
                fetched_at=str(meta.get("fetched_at", "")),
                distance=float(dist) if dist is not None else None,
            )
        )
    return out


def _date_key(value: str) -> int:
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if not digits:
        return 0
    return int(digits[:14].ljust(8, "0"))
