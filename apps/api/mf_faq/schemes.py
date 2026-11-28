from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Scheme:
    scheme_id: str
    scheme_name: str
    url: str
    aliases: tuple[str, ...] = field(default_factory=tuple)


# Canonical registry for the five HDFC Direct Growth schemes (Groww-only URLs).
SCHEMES: tuple[Scheme, ...] = (
    Scheme(
        scheme_id="hdfc-mid-cap-fund-direct-growth",
        scheme_name="HDFC Mid Cap Fund - Direct Growth",
        url="https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
        aliases=(
            "hdfc mid cap",
            "hdfc midcap",
            "mid cap direct",
            "midcap direct",
            "hdfc mid cap fund",
            "hdfc mid cap fund direct growth",
        ),
    ),
    Scheme(
        scheme_id="hdfc-small-cap-fund-direct-growth",
        scheme_name="HDFC Small Cap Fund - Direct Growth",
        url="https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth",
        aliases=(
            "hdfc small cap",
            "hdfc smallcap",
            "small cap direct",
            "smallcap direct",
            "hdfc small cap fund",
            "hdfc small cap fund direct growth",
        ),
    ),
    Scheme(
        scheme_id="hdfc-large-cap-fund-direct-growth",
        scheme_name="HDFC Large Cap Fund - Direct Growth",
        url="https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
        aliases=(
            "hdfc large cap",
            "hdfc largecap",
            "large cap direct",
            "largecap direct",
            "hdfc large cap fund",
            "hdfc large cap fund direct growth",
        ),
    ),
    Scheme(
        scheme_id="hdfc-silver-etf-fof-direct-growth",
        scheme_name="HDFC Silver ETF FoF - Direct Growth",
        url="https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth",
        aliases=(
            "hdfc silver",
            "hdfc silver etf",
            "silver etf fof",
            "hdfc silver etf fof",
            "hdfc silver etf fund of fund",
            "hdfc silver etf fof direct growth",
        ),
    ),
    Scheme(
        scheme_id="hdfc-multi-cap-fund-direct-growth",
        scheme_name="HDFC Multi Cap Fund - Direct Growth",
        url="https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth",
        aliases=(
            "hdfc multi cap",
            "hdfc multicap",
            "multi cap direct",
            "multicap direct",
            "hdfc multi cap fund",
            "hdfc multi cap fund direct growth",
        ),
    ),
)

ALLOWED_URLS: frozenset[str] = frozenset(s.url for s in SCHEMES)
SCHEME_BY_ID: dict[str, Scheme] = {s.scheme_id: s for s in SCHEMES}
SCHEME_BY_URL: dict[str, Scheme] = {s.url: s for s in SCHEMES}

CORE_FACT_TYPES: frozenset[str] = frozenset(
    {
        "expense_ratio",
        "exit_load",
        "sip_min",
        "riskometer",
        "benchmark",
    }
)


def resolve_scheme(query: str) -> Scheme | None:
    """Resolve a scheme from free text using aliases / scheme names."""
    q = query.lower().strip()
    for scheme in SCHEMES:
        if scheme.scheme_id in q or scheme.scheme_name.lower() in q:
            return scheme
        for alias in scheme.aliases:
            if alias in q:
                return scheme
    return None
