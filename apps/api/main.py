"""Uvicorn entrypoint: `uvicorn main:app --reload` from `apps/api`."""

from __future__ import annotations

from mf_faq.api.app import app

__all__ = ["app"]
