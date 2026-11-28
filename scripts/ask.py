#!/usr/bin/env python3
"""CLI for P1 answer_query — no HTTP API required."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from mf_faq.rag import answer_query  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask the facts-only MF FAQ assistant")
    parser.add_argument("question", nargs="+", help="User question")
    parser.add_argument(
        "--prior-scheme",
        default=None,
        help="Optional prior scheme_id for follow-up disambiguation",
    )
    args = parser.parse_args()
    question = " ".join(args.question)
    response = answer_query(question, prior_scheme_id=args.prior_scheme)
    print(json.dumps(response.to_dict(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
