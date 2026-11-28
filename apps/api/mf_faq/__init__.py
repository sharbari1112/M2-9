"""Mutual Fund FAQ assistant — shared library (corpus + RAG + API)."""

from __future__ import annotations

from typing import Any

from mf_faq.models import Response

__version__ = "0.4.0"
__all__ = ["Response", "answer_query", "__version__"]


def __getattr__(name: str) -> Any:
    # Lazy: avoid importing chromadb/sentence-transformers on every `import mf_faq`
    if name == "answer_query":
        from mf_faq.rag import answer_query as _answer_query

        return _answer_query
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
