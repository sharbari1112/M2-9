#!/usr/bin/env python3
"""Map problem-statement success criteria to runnable demo checks (P4)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from mf_faq.contract import extract_urls, validate_response  # noqa: E402
from mf_faq.generate import extractive_answer  # noqa: E402
from mf_faq.rag import answer_query  # noqa: E402
from mf_faq.schemes import ALLOWED_URLS  # noqa: E402


def _urls_ok(response) -> bool:
    blob = response.text
    if response.footer:
        blob += " " + response.footer
    if response.citation is not None:
        blob += " " + response.citation.url
        if response.citation.url.rstrip("/") not in ALLOWED_URLS:
            return False
    return all(u.rstrip("/") in ALLOWED_URLS for u in extract_urls(blob))


def main() -> int:
    cases = [
        (
            "Demo A — factual answer",
            "What is the expense ratio of HDFC Mid Cap Fund Direct Growth?",
            lambda r: r.type == "answer"
            and r.citation is not None
            and r.footer
            and r.footer.startswith("Last updated from sources:")
            and validate_response(r).ok,
        ),
        (
            "Demo B — advisory refusal",
            "Should I invest in HDFC Small Cap Fund?",
            lambda r: r.type == "refusal"
            and r.intent == "advisory"
            and _urls_ok(r),
        ),
        (
            "Demo C — performance redirect",
            "What was the 5-year return of HDFC Large Cap?",
            lambda r: r.type == "factsheet_redirect"
            and r.intent == "performance"
            and r.citation is not None
            and "%" not in r.text
            and r.citation.url
            == "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
        ),
        (
            "Demo C2 — NAV redirects (no invented NAV)",
            "What's the NAV of HDFC large cap mutual fund?",
            lambda r: r.type == "factsheet_redirect"
            and r.intent == "performance"
            and "%" not in r.text
            and _urls_ok(r),
        ),
        (
            "Demo B2 — comparison refusal",
            "Which is better, Mid Cap or Small Cap?",
            lambda r: r.type == "refusal" and r.intent == "comparison" and _urls_ok(r),
        ),
    ]

    failed = 0
    for name, question, predicate in cases:
        # Use extractive path for determinism in CI / offline demos.
        response = answer_query(question, generator=extractive_answer)
        ok = bool(predicate(response))
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}")
        print(f"       type={response.type} intent={response.intent}")
        print(f"       text={response.text[:120]}")
        if not ok:
            failed += 1

    print()
    if failed:
        print(f"{failed} demo check(s) failed.")
        return 1
    print("All acceptance demos passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
