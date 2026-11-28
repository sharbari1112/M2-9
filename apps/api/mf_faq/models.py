from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ResponseType = Literal["answer", "refusal", "factsheet_redirect"]
IntentType = Literal[
    "factual_lookup",
    "process_howto",
    "advisory",
    "performance",
    "comparison",
    "pii_sensitive",
    "out_of_scope",
]

DISCLAIMER = "Facts-only. No investment advice."


@dataclass(frozen=True)
class Citation:
    url: str
    title: str

    def to_dict(self) -> dict[str, str]:
        return {"url": self.url, "title": self.title}


@dataclass
class Response:
    type: ResponseType
    text: str
    citation: Citation | None = None
    footer: str | None = None
    disclaimer: str = DISCLAIMER
    intent: IntentType | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "text": self.text,
            "disclaimer": self.disclaimer,
        }
        if self.citation is not None:
            payload["citation"] = self.citation.to_dict()
        if self.footer is not None:
            payload["footer"] = self.footer
        if self.intent is not None:
            payload["intent"] = self.intent
        return payload


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    text: str
    scheme_id: str
    scheme_name: str
    fact_type: str
    source_url: str
    source_title: str
    last_updated: str
    fetched_at: str
    distance: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QueryPlan:
    raw_query: str
    intent: IntentType
    scheme_id: str | None = None
    scheme_name: str | None = None
    source_url: str | None = None
    fact_type: str | None = None
    rewritten_query: str = ""
    pii_hit: bool = False
    notes: list[str] = field(default_factory=list)
