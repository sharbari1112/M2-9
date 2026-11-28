from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from bs4 import BeautifulSoup


@dataclass
class ExtractedFact:
    fact_type: str
    text: str
    value: str | None = None


@dataclass
class ExtractedPage:
    scheme_id: str
    scheme_name: str
    source_url: str
    source_title: str
    last_updated: str
    facts: list[ExtractedFact]
    about_text: str | None = None


_RISK_RE = re.compile(
    r"\b(Low to Moderate Risk|Moderately High Risk|Very High Risk|High Risk|Moderate Risk|Low Risk)\b",
    re.I,
)
_EXPENSE_RE = re.compile(
    r"Expense\s*ratio[^0-9%]{0,40}(\d+(?:\.\d+)?)\s*%",
    re.I,
)
_SIP_RE = re.compile(
    r"Min(?:imum)?\.?\s*(?:for\s+)?SIP[^₹Rs0-9]{0,20}(?:₹|Rs\.?\s*)?\s*([\d,]+)",
    re.I,
)
_EXIT_LOAD_RE = re.compile(
    r"(Exit\s*load[^.]{0,160}\.)",
    re.I,
)
_BENCHMARK_RE = re.compile(
    r"Fund\s+benchmark\s+([^\n<]+?)(?:\s+Scheme Information Document|\s*$)",
    re.I,
)
_LOCK_IN_RE = re.compile(
    r"(lock[\s-]?in[^.]{0,120}\.)",
    re.I,
)
_NAV_DATE_RE = re.compile(
    r"NAV:\s*(\d{1,2}\s+[A-Za-z]{3}\s+'?\d{2,4})",
    re.I,
)


def extract_facts_from_html(
    html: str,
    *,
    scheme_id: str,
    scheme_name: str,
    source_url: str,
) -> ExtractedPage:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    text = _normalize_ws(soup.get_text("\n", strip=True))
    title = _page_title(soup, scheme_name)
    last_updated = _infer_last_updated(text) or date.today().isoformat()

    facts: list[ExtractedFact] = []

    expense = _EXPENSE_RE.search(text)
    if expense:
        val = expense.group(1)
        facts.append(
            ExtractedFact(
                fact_type="expense_ratio",
                value=f"{val}%",
                text=(
                    f"The expense ratio (TER) of {scheme_name} is {val}% "
                    f"as listed on the Groww scheme page."
                ),
            )
        )

    risk = _RISK_RE.search(text)
    if risk:
        val = risk.group(1)
        # Normalize casing from page
        display = val if val[0].isupper() else val.title()
        facts.append(
            ExtractedFact(
                fact_type="riskometer",
                value=display,
                text=(
                    f"The riskometer classification for {scheme_name} is {display}."
                ),
            )
        )

    sip = _SIP_RE.search(text)
    if sip:
        amount = sip.group(1).replace(",", "")
        facts.append(
            ExtractedFact(
                fact_type="sip_min",
                value=amount,
                text=(
                    f"The minimum SIP amount for {scheme_name} is ₹{amount}."
                ),
            )
        )

    exit_m = _EXIT_LOAD_RE.search(text)
    if exit_m:
        sentence = _normalize_ws(exit_m.group(1))
        # Prefer the concrete "Exit load of …" form when present
        concrete = re.search(
            r"Exit load of [^.]+\.",
            text,
            re.I,
        )
        if concrete:
            sentence = _normalize_ws(concrete.group(0))
        facts.append(
            ExtractedFact(
                fact_type="exit_load",
                value=sentence,
                text=f"For {scheme_name}: {sentence}",
            )
        )

    bench = _BENCHMARK_RE.search(text)
    if bench:
        benchmark = _normalize_ws(bench.group(1))
        # Trim trailing SID noise
        benchmark = re.sub(r"\s+Scheme Information Document.*$", "", benchmark, flags=re.I)
        facts.append(
            ExtractedFact(
                fact_type="benchmark",
                value=benchmark,
                text=f"The fund benchmark for {scheme_name} is {benchmark}.",
            )
        )

    lock = _LOCK_IN_RE.search(text)
    if lock:
        lock_sentence = _normalize_ws(lock.group(1))
        facts.append(
            ExtractedFact(
                fact_type="lock_in",
                value=lock_sentence,
                text=f"For {scheme_name}: {lock_sentence}",
            )
        )
    else:
        # Equity open-ended schemes on Groww typically have no ELSS lock-in;
        # record explicit absence when page does not mention lock-in.
        facts.append(
            ExtractedFact(
                fact_type="lock_in",
                value="None stated on source page",
                text=(
                    f"{scheme_name}: no lock-in period is stated on the Groww scheme page "
                    f"(not presented as an ELSS/tax-saver lock-in scheme on this page)."
                ),
            )
        )

    about = _extract_about(text, scheme_name)
    if about:
        facts.append(
            ExtractedFact(
                fact_type="process",
                value=None,
                text=about,
            )
        )

    return ExtractedPage(
        scheme_id=scheme_id,
        scheme_name=scheme_name,
        source_url=source_url,
        source_title=title,
        last_updated=last_updated,
        facts=facts,
        about_text=about,
    )


def facts_to_dict(page: ExtractedPage) -> dict[str, Any]:
    return {
        "scheme_id": page.scheme_id,
        "scheme_name": page.scheme_name,
        "source_url": page.source_url,
        "source_title": page.source_title,
        "last_updated": page.last_updated,
        "facts": [
            {"fact_type": f.fact_type, "value": f.value, "text": f.text}
            for f in page.facts
        ],
    }


def _page_title(soup: BeautifulSoup, fallback: str) -> str:
    if soup.title and soup.title.string:
        return _normalize_ws(soup.title.string.split(" - ")[0])
    h1 = soup.find("h1")
    if h1:
        return _normalize_ws(h1.get_text(" ", strip=True))
    return fallback


def _infer_last_updated(text: str) -> str | None:
    m = _NAV_DATE_RE.search(text)
    if not m:
        return None
    raw = m.group(1).replace("'", "")
    # e.g. 25 Nov 26 or 25 Nov 2026
    for fmt in ("%d %b %Y", "%d %b %y"):
        try:
            from datetime import datetime

            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _extract_about(text: str, scheme_name: str) -> str | None:
    # Prefer the "About …" / investment objective block when present
    about_m = re.search(
        rf"(About\s+{re.escape(scheme_name)}.+?)(?:Fund house|Custodian|$)",
        text,
        re.I | re.S,
    )
    obj_m = re.search(
        r"(Investment Objective\s*.+?)(?:Fund house|Fund management|Custodian|$)",
        text,
        re.I | re.S,
    )
    parts: list[str] = []
    if about_m:
        parts.append(_normalize_ws(about_m.group(1))[:1200])
    if obj_m:
        parts.append(_normalize_ws(obj_m.group(1))[:600])
    if not parts:
        return None
    return " ".join(parts)


def _normalize_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
