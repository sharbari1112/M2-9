from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    vector_db: Literal["ok", "empty", "unavailable"] = "unavailable"
    chunk_count: int | None = None
    groq_configured: bool = False
    llm: Literal["groq", "extractive"] = "extractive"


class ThreadCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class ThreadRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)


class ThreadOut(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    example_seeded: bool = False


class CitationOut(BaseModel):
    url: str
    title: str


class MessageOut(BaseModel):
    id: str
    thread_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    created_at: str
    type: str | None = None
    citation: CitationOut | None = None
    footer: str | None = None
    disclaimer: str | None = None
    intent: str | None = None


class ChatMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class ChatMessageResponse(BaseModel):
    type: Literal["answer", "refusal", "factsheet_redirect"]
    text: str
    disclaimer: str
    citation: CitationOut | None = None
    footer: str | None = None
    intent: str | None = None
    user_message_id: str
    assistant_message_id: str


class SchemeOut(BaseModel):
    scheme_id: str
    scheme_name: str
    url: str


class MetaSchemesResponse(BaseModel):
    schemes: list[SchemeOut]
    example_questions: list[str]


class MetaDisclaimerResponse(BaseModel):
    disclaimer: str


class ErrorBody(BaseModel):
    detail: str
    code: str | None = None


def message_to_out(msg: Any) -> MessageOut:
    citation = None
    if msg.citation is not None:
        citation = CitationOut(url=msg.citation.url, title=msg.citation.title)
    return MessageOut(
        id=msg.id,
        thread_id=msg.thread_id,
        role=msg.role,
        content=msg.content,
        created_at=msg.created_at,
        type=msg.type,
        citation=citation,
        footer=msg.footer,
        disclaimer=msg.disclaimer,
        intent=msg.intent,
    )
