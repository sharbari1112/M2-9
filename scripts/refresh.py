#!/usr/bin/env python3
"""Corpus refresh: ingest (hash-skip) → embed → validate.

Re-fetches only the locked 5 Groww pages. Unchanged HTML is reused via
content-hash skip unless --force is passed.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent


def _run(script: str, extra: list[str] | None = None) -> int:
    cmd = [sys.executable, str(SCRIPTS / script), *(extra or [])]
    print(f"\n==> {' '.join(cmd)}")
    completed = subprocess.run(cmd, cwd=str(REPO_ROOT))
    return int(completed.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Refresh Groww corpus, re-embed, and validate"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-fetch Groww pages even when content hash is unchanged",
    )
    parser.add_argument(
        "--skip-validate",
        action="store_true",
        help="Skip scripts/validate_corpus.py after embed",
    )
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Pass --no-reset to embed.py (keep existing Chroma collection)",
    )
    args = parser.parse_args()

    ingest_args = ["--force"] if args.force else []
    rc = _run("ingest.py", ingest_args)
    if rc != 0:
        return rc

    embed_args = ["--no-reset"] if args.no_reset else []
    rc = _run("embed.py", embed_args)
    if rc != 0:
        return rc

    if not args.skip_validate:
        rc = _run("validate_corpus.py")
        if rc != 0:
            return rc

    print("\nRefresh complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
