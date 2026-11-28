from __future__ import annotations

import re
from dataclasses import dataclass

# Patterns cover PAN, Aadhaar, email, phone, OTP, and long account/folio numbers.
# Matches are never returned to callers for logging — only boolean / category.

_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
_AADHAAR = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE = re.compile(
    r"(?:\+?91[\s-]?)?(?:\b0?\d{10}\b|\b[6-9]\d{9}\b)"
)
_OTP = re.compile(
    r"\b(?:otp|one[\s-]?time[\s-]?password)\b.{0,20}\b\d{4,8}\b|\b\d{4,8}\b.{0,20}\b(?:otp|one[\s-]?password)\b",
    re.IGNORECASE,
)
_ACCOUNT = re.compile(
    r"\b(?:folio|account|a/?c|bank\s*account|demat)\b.{0,30}\b\d{8,18}\b|\b\d{10,18}\b",
    re.IGNORECASE,
)

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pan", _PAN),
    ("aadhaar", _AADHAAR),
    ("email", _EMAIL),
    ("otp", _OTP),
    ("account", _ACCOUNT),
    ("phone", _PHONE),
)


@dataclass(frozen=True)
class PiiScanResult:
    detected: bool
    categories: tuple[str, ...] = ()


def scan_pii(text: str) -> PiiScanResult:
    """Detect PII-like content. Never returns the matched substrings."""
    if not text or not text.strip():
        return PiiScanResult(detected=False)

    hits: list[str] = []
    for name, pattern in _PATTERNS:
        if pattern.search(text):
            hits.append(name)
    categories = tuple(dict.fromkeys(hits))
    return PiiScanResult(detected=bool(categories), categories=categories)


def contains_pii(text: str) -> bool:
    return scan_pii(text).detected
