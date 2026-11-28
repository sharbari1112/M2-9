from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb
from chromadb.api.models.Collection import Collection
from chromadb.utils import embedding_functions

from mf_faq.chunk import Chunk
from mf_faq.config import Settings, get_settings


def get_embedding_fn(settings: Settings | None = None):
    settings = settings or get_settings()
    return embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=settings.embedding_model
    )


def get_collection(
    settings: Settings | None = None,
    *,
    reset: bool = False,
) -> Collection:
    settings = settings or get_settings()
    path = Path(settings.vector_db_path)
    path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(path))
    if reset:
        try:
            client.delete_collection(settings.chroma_collection)
        except Exception:
            pass
    return client.get_or_create_collection(
        name=settings.chroma_collection,
        embedding_function=get_embedding_fn(settings),
        metadata={"hnsw:space": "cosine"},
    )


def upsert_chunks(collection: Collection, chunks: list[Chunk]) -> int:
    if not chunks:
        return 0
    collection.upsert(
        ids=[c.chunk_id for c in chunks],
        documents=[c.text for c in chunks],
        metadatas=[c.metadata() for c in chunks],
    )
    return len(chunks)


def query_chunks(
    collection: Collection,
    query: str,
    *,
    n_results: int = 3,
    where: dict[str, Any] | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "query_texts": [query],
        "n_results": n_results,
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where
    return collection.query(**kwargs)
