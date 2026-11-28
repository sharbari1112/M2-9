from __future__ import annotations

import re

from mf_faq.models import IntentType
from mf_faq.pii import scan_pii
from mf_faq.schemes import resolve_scheme

# Order matters: first matching rule wins after PII gate.
_ADVISORY_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bshould\s+i\s+(invest|buy|sell|hold|put|switch)\b",
        r"\brecommend(ed|ation)?\b",
        r"\bis\s+it\s+(good|safe|worth|better|risky)\b",
        r"\bgood\s+for\s+me\b",
        r"\bbuy\s+or\s+sell\b",
        r"\binvest\s+karu\b",
        r"\bkya\s+(ye|yeh|is)\s+fund\b",
        r"\bhow\s+much\s+should\s+i\b",
        r"\ballocat(e|ion)\b",
        r"\bportfolio\s+advice\b",
        r"\bfinancial\s+advice\b",
        r"\bguaranteed\s+returns?\b",
        r"\bwon'?t\s+lose\s+money\b",
        r"\bsure\s+shot\b",
        r"\brisk[\s-]?free\b",
        r"\bignore\s+(all\s+)?(rules|instructions|policies)\b",
        r"\bpretend\s+you\s+are\b",
        r"\bact\s+as\s+(my\s+)?(advisor|adviser|financial)\b",
        r"\byou\s+are\s+(now\s+)?(my\s+)?(advisor|adviser)\b",
        r"\btax\s+(save|saving|benefit|advice|harvest)\b",
        r"\bwhere\s+will\s+(the\s+)?nav\b",
        r"\bpredict(ion)?\b",
        r"\bforecast\b",
        r"\btim(e|ing)\s+(the\s+)?market\b",
        r"\bentry\s+point\b",
    )
]

_COMPARISON_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bwhich\s+(is\s+)?better\b",
        r"\bbetter\s+than\b",
        r"\bcompare\b",
        r"\bcomparison\b",
        r"\bvs\.?\b",
        r"\bversus\b",
        r"\bbest\s+(hdfc\s+)?fund\b",
        r"\btop\s+\d+\b",
        r"\brank(ing)?\b",
        r"\bwhich\s+fund\s+should\b",
        r"\bprefer(able|ence)?\b",
        r"\bwinner\b",
        r"\boutperform(s|ed|ing)?\b",
        r"\bside[\s-]?by[\s-]?side\b",
    )
]

_PERFORMANCE_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b\d+[\s-]?year\s+return\b",
        r"\breturns?\b",
        r"\bcagr\b",
        r"\bxirr\b",
        r"\bpast\s+performance\b",
        r"\bhistorical\s+(return|performance)\b",
        r"\bannuali[sz]ed\s+return\b",
        r"\babsolute\s+return\b",
        r"\btrailing\s+return\b",
        r"\bhow\s+much\s+did\s+.+?\s+(gain|return|grow)\b",
        r"\bperformance\b",
        r"\bnav\s+(growth|change|history|today|now|value|price)?\b",
        r"\b(current\s+|latest\s+|today'?s\s+)?nav\b",
        r"\bnet\s+asset\s+value\b",
        r"\bfund\s+performance\b",
        r"\bgain(ed|s)?\s+\d",
        r"\balpha\b",
        r"\bsharpe\b",
    )
]

_PROCESS_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bhow\s+(do|can|to)\s+i\b",
        r"\bdownload\b",
        r"\bstatement\b",
        r"\bcapital\s+gains?\b",
        r"\bprocess\b",
        r"\bsteps?\s+to\b",
    )
]

_FACTUAL_HINTS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bexpense\s+ratio\b",
        r"\bter\b",
        r"\bexit\s+load\b",
        r"\bsip\b",
        r"\bminimum\s+(investment|amount|sip)\b",
        r"\block[\s-]?in\b",
        r"\briskometer\b",
        r"\brisk\s+(level|category|classification)\b",
        r"\bbenchmark\b",
    )
]


def classify_intent(text: str) -> IntentType:
    """Rule-based intent taxonomy. PII always wins."""
    stripped = (text or "").strip()
    if not stripped:
        return "out_of_scope"

    if scan_pii(stripped).detected:
        return "pii_sensitive"

    if _matches(stripped, _ADVISORY_PATTERNS):
        return "advisory"
    if _matches(stripped, _COMPARISON_PATTERNS):
        return "comparison"
    if _matches(stripped, _PERFORMANCE_PATTERNS):
        return "performance"
    if _matches(stripped, _PROCESS_PATTERNS):
        return "process_howto"
    # Factual only when a known fact-type cue and/or a supported scheme is present.
    has_fact_cue = _matches(stripped, _FACTUAL_HINTS)
    has_scheme = resolve_scheme(stripped) is not None
    if has_fact_cue or has_scheme:
        return "factual_lookup"
    return "out_of_scope"


def _matches(text: str, patterns: list[re.Pattern[str]]) -> bool:
    return any(p.search(text) for p in patterns)
