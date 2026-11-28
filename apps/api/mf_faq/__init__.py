"""Mutual Fund FAQ assistant — shared library (corpus + RAG + API)."""

from mf_faq.models import Response
from mf_faq.rag import answer_query

__version__ = "0.4.0"
__all__ = ["Response", "answer_query", "__version__"]
