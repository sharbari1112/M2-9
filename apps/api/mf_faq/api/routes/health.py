from __future__ import annotations

from fastapi import APIRouter

from mf_faq import __version__
from mf_faq.api.schemas import HealthResponse
from mf_faq.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    vector_db, chunk_count = _vector_db_status()
    status = "ok" if vector_db == "ok" else "degraded"
    groq_configured = bool(settings.groq_api_key and settings.groq_api_key.strip())
    return HealthResponse(
        status=status,
        version=__version__,
        vector_db=vector_db,
        chunk_count=chunk_count,
        groq_configured=groq_configured,
        llm="groq" if groq_configured else "extractive",
    )


def _vector_db_status() -> tuple[str, int | None]:
    """Check Chroma reachability without loading the embedding model."""
    settings = get_settings()
    try:
        import chromadb

        client = chromadb.PersistentClient(path=str(settings.vector_db_path))
        collection = client.get_collection(name=settings.chroma_collection)
        count = int(collection.count())
        if count <= 0:
            return "empty", 0
        return "ok", count
    except Exception:  # noqa: BLE001 — health must stay cheap and resilient
        return "unavailable", None
