from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

from mf_faq.config import Settings, get_settings
from mf_faq.models import Citation, Response
from mf_faq.schemes import SCHEME_BY_URL, resolve_scheme

Role = Literal["user", "assistant", "system"]


def _utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_id() -> str:
    return str(uuid.uuid4())


@dataclass
class ThreadRecord:
    id: str
    title: str
    created_at: str
    updated_at: str
    example_seeded: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "example_seeded": self.example_seeded,
        }


@dataclass
class MessageRecord:
    id: str
    thread_id: str
    role: Role
    content: str
    created_at: str
    type: str | None = None
    citation: Citation | None = None
    footer: str | None = None
    disclaimer: str | None = None
    intent: str | None = None
    idempotency_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "thread_id": self.thread_id,
            "role": self.role,
            "content": self.content,
            "created_at": self.created_at,
        }
        if self.type is not None:
            payload["type"] = self.type
        if self.citation is not None:
            payload["citation"] = self.citation.to_dict()
        if self.footer is not None:
            payload["footer"] = self.footer
        if self.disclaimer is not None:
            payload["disclaimer"] = self.disclaimer
        if self.intent is not None:
            payload["intent"] = self.intent
        return payload


class ThreadStore:
    """SQLite-backed thread and message persistence."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS threads (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    example_seeded INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    type TEXT,
                    citation_json TEXT,
                    footer TEXT,
                    disclaimer TEXT,
                    intent TEXT,
                    created_at TEXT NOT NULL,
                    idempotency_key TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_messages_thread_created
                    ON messages(thread_id, created_at);

                CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_idempotency
                    ON messages(thread_id, idempotency_key)
                    WHERE idempotency_key IS NOT NULL;
                """
            )

    def list_threads(self) -> list[ThreadRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM threads ORDER BY updated_at DESC"
            ).fetchall()
        return [self._row_to_thread(r) for r in rows]

    def get_thread(self, thread_id: str) -> ThreadRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM threads WHERE id = ?", (thread_id,)
            ).fetchone()
        return self._row_to_thread(row) if row else None

    def create_thread(self, title: str | None = None) -> ThreadRecord:
        now = _utcnow()
        thread = ThreadRecord(
            id=_new_id(),
            title=(title or "New chat").strip() or "New chat",
            created_at=now,
            updated_at=now,
            example_seeded=False,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO threads (id, title, created_at, updated_at, example_seeded)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    thread.id,
                    thread.title,
                    thread.created_at,
                    thread.updated_at,
                    0,
                ),
            )
        return thread

    def rename_thread(self, thread_id: str, title: str) -> ThreadRecord | None:
        title = title.strip()
        if not title:
            raise ValueError("title must be non-empty")
        now = _utcnow()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE threads SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, thread_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM threads WHERE id = ?", (thread_id,)
            ).fetchone()
        return self._row_to_thread(row) if row else None

    def delete_thread(self, thread_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
            return cur.rowcount > 0

    def list_messages(
        self, thread_id: str, *, limit: int | None = None
    ) -> list[MessageRecord]:
        sql = "SELECT * FROM messages WHERE thread_id = ? ORDER BY created_at ASC"
        params: list[Any] = [thread_id]
        if limit is not None:
            # Last N messages still ordered ascending for callers.
            sql = """
                SELECT * FROM (
                    SELECT * FROM messages
                    WHERE thread_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                ) AS recent
                ORDER BY created_at ASC
            """
            params = [thread_id, limit]
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_message(r) for r in rows]

    def get_turn_by_idempotency(
        self, thread_id: str, idempotency_key: str
    ) -> tuple[MessageRecord, MessageRecord] | None:
        """Return (user, assistant) pair for a prior idempotent chat turn."""
        with self._connect() as conn:
            assistant_row = conn.execute(
                """
                SELECT * FROM messages
                WHERE thread_id = ? AND idempotency_key = ? AND role = 'assistant'
                """,
                (thread_id, idempotency_key),
            ).fetchone()
            if assistant_row is None:
                return None
            user_row = conn.execute(
                """
                SELECT * FROM messages
                WHERE thread_id = ? AND role = 'user' AND created_at <= ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (thread_id, assistant_row["created_at"]),
            ).fetchone()
        if user_row is None:
            return None
        return self._row_to_message(user_row), self._row_to_message(assistant_row)

    def add_turn(
        self,
        thread_id: str,
        *,
        user_content: str,
        response: Response,
        idempotency_key: str | None = None,
        auto_title: bool = True,
    ) -> tuple[MessageRecord, MessageRecord]:
        """Persist user + assistant messages for one chat turn."""
        now = _utcnow()
        user_msg = MessageRecord(
            id=_new_id(),
            thread_id=thread_id,
            role="user",
            content=user_content,
            created_at=now,
        )
        assistant_msg = MessageRecord(
            id=_new_id(),
            thread_id=thread_id,
            role="assistant",
            content=response.text,
            created_at=now,
            type=response.type,
            citation=response.citation,
            footer=response.footer,
            disclaimer=response.disclaimer,
            intent=response.intent,
            idempotency_key=idempotency_key,
        )

        with self._connect() as conn:
            thread = conn.execute(
                "SELECT * FROM threads WHERE id = ?", (thread_id,)
            ).fetchone()
            if thread is None:
                raise KeyError(thread_id)

            conn.execute(
                """
                INSERT INTO messages (
                    id, thread_id, role, content, type, citation_json,
                    footer, disclaimer, intent, created_at, idempotency_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_msg.id,
                    thread_id,
                    user_msg.role,
                    user_msg.content,
                    None,
                    None,
                    None,
                    None,
                    None,
                    user_msg.created_at,
                    None,
                ),
            )
            citation_json = (
                json.dumps(response.citation.to_dict())
                if response.citation is not None
                else None
            )
            conn.execute(
                """
                INSERT INTO messages (
                    id, thread_id, role, content, type, citation_json,
                    footer, disclaimer, intent, created_at, idempotency_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assistant_msg.id,
                    thread_id,
                    assistant_msg.role,
                    assistant_msg.content,
                    assistant_msg.type,
                    citation_json,
                    assistant_msg.footer,
                    assistant_msg.disclaimer,
                    assistant_msg.intent,
                    assistant_msg.created_at,
                    idempotency_key,
                ),
            )

            new_title = thread["title"]
            if auto_title and thread["title"] == "New chat":
                new_title = _title_from_content(user_content)

            conn.execute(
                "UPDATE threads SET updated_at = ?, title = ? WHERE id = ?",
                (now, new_title, thread_id),
            )

        return user_msg, assistant_msg

    @staticmethod
    def _row_to_thread(row: sqlite3.Row) -> ThreadRecord:
        return ThreadRecord(
            id=row["id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            example_seeded=bool(row["example_seeded"]),
        )

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> MessageRecord:
        citation = None
        raw = row["citation_json"]
        if raw:
            data = json.loads(raw)
            citation = Citation(url=data["url"], title=data["title"])
        return MessageRecord(
            id=row["id"],
            thread_id=row["thread_id"],
            role=row["role"],
            content=row["content"],
            created_at=row["created_at"],
            type=row["type"],
            citation=citation,
            footer=row["footer"],
            disclaimer=row["disclaimer"],
            intent=row["intent"],
            idempotency_key=row["idempotency_key"],
        )


def _title_from_content(content: str, max_len: int = 48) -> str:
    text = " ".join(content.strip().split())
    if len(text) <= max_len:
        return text or "New chat"
    return text[: max_len - 1].rstrip() + "…"


def infer_prior_scheme_id(messages: list[MessageRecord]) -> str | None:
    """Walk recent history (newest first) for a resolvable scheme."""
    for msg in reversed(messages):
        if msg.role == "assistant" and msg.citation is not None:
            scheme = SCHEME_BY_URL.get(msg.citation.url.rstrip("/")) or SCHEME_BY_URL.get(
                msg.citation.url
            )
            if scheme is not None:
                return scheme.scheme_id
        if msg.role == "user":
            scheme = resolve_scheme(msg.content)
            if scheme is not None:
                return scheme.scheme_id
    return None


_store: ThreadStore | None = None


def get_thread_store(settings: Settings | None = None) -> ThreadStore:
    """Return the process-wide ThreadStore (safe for direct / non-FastAPI calls)."""
    global _store
    settings = settings or get_settings()
    path = settings.sqlite_path
    if _store is None or _store.db_path != path:
        _store = ThreadStore(path)
    return _store


def reset_thread_store_cache() -> None:
    """Test helper to force re-bind after switching DATABASE_URL."""
    global _store
    _store = None
