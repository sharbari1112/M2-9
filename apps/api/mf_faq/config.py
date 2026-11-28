from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# M2-9 repo root (apps/api/mf_faq/config.py → parents[3])
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_key: str = ""
    # Groq free-tier chat model (P5). llama-* models are no longer on free plan.
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    # Client-side Groq free-tier budget for openai/gpt-oss-120b
    groq_rpm: int = 30
    groq_rpd: int = 1000
    groq_tpm: int = 8000
    groq_tpd: int = 200_000

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    vector_db_path: Path = REPO_ROOT / "data" / "chroma"
    corpus_manifest_path: Path = REPO_ROOT / "data" / "corpus_manifest.json"
    sources_path: Path = REPO_ROOT / "data" / "sources.yaml"
    raw_data_dir: Path = REPO_ROOT / "data" / "raw"
    chunks_path: Path = REPO_ROOT / "data" / "chunks.jsonl"

    database_url: str = f"sqlite:///{REPO_ROOT / 'data' / 'threads.db'}"
    max_answer_sentences: int = 3
    disclaimer: str = "Facts-only. No investment advice."

    chroma_collection: str = "mf_faq_chunks"

    # API (P2) — align demo RPM with Groq free-tier RPM by default
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    history_window_turns: int = 10
    rate_limit_requests: int = 30
    rate_limit_window_seconds: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        # Railway injects RAILWAY_PUBLIC_DOMAIN (e.g. xxx.up.railway.app)
        railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
        if railway_domain:
            origin = (
                railway_domain
                if railway_domain.startswith("http://")
                or railway_domain.startswith("https://")
                else f"https://{railway_domain}"
            )
            if origin not in origins:
                origins.append(origin)
        return origins

    @property
    def sqlite_path(self) -> Path:
        """Resolve sqlite file path from DATABASE_URL (sqlite:///...)."""
        url = self.database_url
        prefix = "sqlite:///"
        if not url.startswith(prefix):
            raise ValueError(f"Only sqlite:/// DATABASE_URL is supported, got: {url!r}")
        raw = url[len(prefix) :]
        # Strip leading ./ so REPO_ROOT / "./data/..." does not keep a relative segment.
        raw = raw[2:] if raw.startswith("./") else raw
        return _repo_path(Path(raw))

    def model_post_init(self, __context: object) -> None:
        # Relative .env paths must resolve from repo root, not process cwd (apps/api).
        object.__setattr__(self, "vector_db_path", _repo_path(self.vector_db_path))
        object.__setattr__(
            self, "corpus_manifest_path", _repo_path(self.corpus_manifest_path)
        )
        object.__setattr__(self, "sources_path", _repo_path(self.sources_path))
        object.__setattr__(self, "raw_data_dir", _repo_path(self.raw_data_dir))
        object.__setattr__(self, "chunks_path", _repo_path(self.chunks_path))


def _repo_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    parts = path.parts
    if parts and parts[0] in {".", "./"}:
        path = Path(*parts[1:]) if len(parts) > 1 else Path()
    return (REPO_ROOT / path).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
