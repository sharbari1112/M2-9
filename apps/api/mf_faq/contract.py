from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from mf_faq.config import get_settings
from mf_faq.models import Response
from mf_faq.schemes import ALLOWED_URLS

_URL_RE = re.compile(r"https?://[^\s)>\]]+", re.IGNORECASE)
_ADVISORY_PHRASE_RE = re.compile(
    r"\b("
    r"recommend|should\s+invest|should\s+buy|should\s+sell|should\s+hold|"
    r"better\s+than|best\s+fund|guaranteed|must\s+buy|"
    r"i\s+advise|go\s+for\s+this|ideal\s+for\s+you|"
    r"good\s+investment|strong\s+buy|sure\s+shot|"
    r"you\s+should|worth\s+buying"
    r")\b",
    re.IGNORECASE,
)

# Performance redirects must never look like calculated returns.
_CALCULATED_RETURN_RE = re.compile(
    r"("
    r"\b(cagr|xirr)\b|"
    r"\breturned\s+\d|"
    r"\bgained\s+\d|"
    r"\b\d+(\.\d+)?\s*%|"
    r"\b\d+(\.\d+)?\s*percent\b"
    r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ContractResult:
    ok: bool
    errors: tuple[str, ...] = ()


def sentence_count(text: str) -> int:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return len([p for p in parts if p.strip()])


def extract_urls(text: str) -> list[str]:
    return [u.rstrip(".,;)") for u in _URL_RE.findall(text or "")]


def contains_advisory_phrase(text: str) -> bool:
    return bool(_ADVISORY_PHRASE_RE.search(text or ""))


def contains_calculated_return(text: str) -> bool:
    return bool(_CALCULATED_RETURN_RE.search(text or ""))


def validate_response(response: Response) -> ContractResult:
    """Enforce ≤3 sentences, citation allowlist, footer, no extra URLs."""
    settings = get_settings()
    errors: list[str] = []
    max_sentences = settings.max_answer_sentences

    if not (response.text or "").strip():
        errors.append("empty_text")

    if response.type == "answer":
        if sentence_count(response.text) > max_sentences:
            errors.append("too_many_sentences")
        if response.citation is None:
            errors.append("missing_citation")
        else:
            errors.extend(_citation_errors(response.citation.url))
        if not response.footer or not response.footer.startswith(
            "Last updated from sources:"
        ):
            errors.append("missing_footer")
        if contains_advisory_phrase(response.text):
            errors.append("advisory_phrase")

    elif response.type == "factsheet_redirect":
        if response.citation is None:
            errors.append("missing_citation")
        else:
            errors.extend(_citation_errors(response.citation.url))
        if contains_calculated_return(response.text):
            errors.append("calculated_return")
        if contains_advisory_phrase(response.text):
            errors.append("advisory_phrase")

    elif response.type == "refusal":
        if response.citation is not None:
            errors.extend(_citation_errors(response.citation.url))
        for url in extract_urls(response.text or ""):
            if _normalize(url) not in ALLOWED_URLS:
                errors.append(f"extra_url:{url}")

    # Any URL appearing in text/citation/footer must be allowlisted.
    blob_parts = [response.text or "", response.footer or ""]
    if response.citation is not None:
        blob_parts.append(response.citation.url)
        if not assert_citation_allowlisted(response.citation.url):
            errors.append("citation_not_allowlisted")
    for url in extract_urls(" ".join(blob_parts)):
        if _normalize(url) not in ALLOWED_URLS:
            errors.append(f"extra_url:{url}")

    # Deduplicate
    uniq = tuple(dict.fromkeys(errors))
    return ContractResult(ok=not uniq, errors=uniq)


def assert_citation_allowlisted(url: str) -> bool:
    return _normalize(url) in ALLOWED_URLS


def _citation_errors(url: str) -> list[str]:
    normalized = _normalize(url)
    if normalized not in ALLOWED_URLS:
        return ["citation_not_allowlisted"]
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ["citation_invalid"]
    return []


def _normalize(url: str) -> str:
    return (url or "").strip().rstrip("/")
