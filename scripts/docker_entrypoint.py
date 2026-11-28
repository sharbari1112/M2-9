#!/usr/bin/env python3
"""Container entrypoint: ensure volume paths, bootstrap Chroma, start Uvicorn."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _ensure_defaults() -> None:
    """Prefer Railway Variables; fall back to /data volume layout."""
    os.environ.setdefault("VECTOR_DB_PATH", "/data/chroma")
    os.environ.setdefault("DATABASE_URL", "sqlite:////data/threads.db")


def _sqlite_path() -> Path | None:
    url = os.environ.get("DATABASE_URL", "")
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return None
    raw = url[len(prefix) :]
    if raw.startswith("./"):
        raw = raw[2:]
    path = Path(raw)
    if not path.is_absolute():
        path = (REPO_ROOT / path).resolve()
    return path


def _ensure_dirs() -> Path:
    vector_db = Path(os.environ["VECTOR_DB_PATH"])
    if not vector_db.is_absolute():
        vector_db = (REPO_ROOT / vector_db).resolve()
        os.environ["VECTOR_DB_PATH"] = str(vector_db)
    vector_db.mkdir(parents=True, exist_ok=True)

    sqlite_path = _sqlite_path()
    if sqlite_path is not None:
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)

    return vector_db


def _chunks_fingerprint() -> str:
    chunks = REPO_ROOT / "data" / "chunks.jsonl"
    if not chunks.is_file():
        raise FileNotFoundError(
            f"Missing {chunks}. Image must include data/chunks.jsonl."
        )
    return hashlib.sha256(chunks.read_bytes()).hexdigest()


def _bootstrap_chroma(vector_db: Path) -> None:
    marker = vector_db / ".corpus_sha256"
    expected = _chunks_fingerprint()
    force = os.environ.get("FORCE_CHROMA_REBUILD", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }

    if (
        not force
        and marker.is_file()
        and marker.read_text(encoding="utf-8").strip() == expected
    ):
        print(
            f"Chroma up to date (corpus sha256={expected[:12]}…)",
            flush=True,
        )
        return

    reason = "forced" if force else "missing or stale marker"
    print(f"Bootstrapping Chroma from data/chunks.jsonl ({reason})…", flush=True)
    subprocess.check_call(
        [sys.executable, str(REPO_ROOT / "scripts" / "embed.py")],
        cwd=str(REPO_ROOT),
    )
    marker.write_text(expected + "\n", encoding="utf-8")
    print("Chroma bootstrap complete.", flush=True)


def main() -> None:
    _ensure_defaults()
    vector_db = _ensure_dirs()
    _bootstrap_chroma(vector_db)

    port = os.environ.get("PORT", "8000")
    api_dir = REPO_ROOT / "apps" / "api"
    os.chdir(api_dir)
    argv = [
        sys.executable,
        "-m",
        "uvicorn",
        "main:app",
        "--host",
        "0.0.0.0",
        "--port",
        str(port),
    ]
    print(f"Starting Uvicorn on 0.0.0.0:{port}", flush=True)
    os.execv(sys.executable, argv)


if __name__ == "__main__":
    main()
