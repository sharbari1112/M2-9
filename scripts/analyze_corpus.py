#!/usr/bin/env python3
"""One-off corpus research for chunking / embedding / vector DB decisions."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
chunks = [
    json.loads(line)
    for line in (ROOT / "data" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
facts = [
    json.loads(path.read_text(encoding="utf-8"))
    for path in sorted((ROOT / "data" / "raw").glob("*.facts.json"))
]


def summarize(name: str, vals: list[float | int]) -> None:
    ordered = sorted(vals)
    p90 = ordered[max(0, int(0.9 * len(ordered)) - 1)]
    print(
        f"{name}: min={min(vals)} max={max(vals)} "
        f"mean={statistics.mean(vals):.1f} median={statistics.median(vals):.1f} p90={p90}"
    )


print("=== CHUNK STATS ===")
print(f"n_chunks={len(chunks)}")
print(f"schemes={len({c['scheme_id'] for c in chunks})}")
print(f"fact_types={sorted({c['fact_type'] for c in chunks})}")

lens_chars = [len(c["text"]) for c in chunks]
lens_words = [len(c["text"].split()) for c in chunks]
lens_tok_w = [round(w * 1.3) for w in lens_words]
lens_tok_c = [round(c / 4) for c in lens_chars]

summarize("chars", lens_chars)
summarize("words", lens_words)
summarize("approx_tok(words*1.3)", lens_tok_w)
summarize("approx_tok(chars/4)", lens_tok_c)

print("\n=== BY FACT TYPE ===")
by_ft: dict[str, list[int]] = defaultdict(list)
for c in chunks:
    by_ft[c["fact_type"]].append(len(c["text"].split()))
for ft, ws in sorted(by_ft.items()):
    sample = next(c["text"] for c in chunks if c["fact_type"] == ft)
    print(
        f"{ft}: n={len(ws)} words_mean={statistics.mean(ws):.1f} "
        f"words_max={max(ws)} sample={sample[:90]!r}"
    )

print("\n=== BY SCHEME ===")
for scheme, n in Counter(c["scheme_id"] for c in chunks).items():
    print(f"{scheme}: {n}")

print("\n=== UNIQUENESS / NEAR-DUP RISK ===")
print(f"unique_texts={len({c['text'] for c in chunks})}/{len(chunks)}")
templates: list[tuple[str, str]] = []
for c in chunks:
    templated = re.sub(r"HDFC .+? - Direct Growth", "SCHEME", c["text"])
    templates.append((c["fact_type"], templated))
print("unique_templates_per_fact:")
for ft in sorted({t[0] for t in templates}):
    unique = {t for f, t in templates if f == ft}
    total = sum(1 for f, _ in templates if f == ft)
    print(f"  {ft}: {len(unique)} unique of {total}")

print("\n=== VALUE CARDINALITY (facts.json) ===")
for fact_doc in facts:
    print(f"\n{fact_doc['scheme_id']}:")
    for fact in fact_doc["facts"]:
        print(
            f"  {fact['fact_type']}: value={fact.get('value')!r} "
            f"words={len(fact['text'].split())}"
        )

print("\n=== EXIT LOAD QUALITY ===")
for c in chunks:
    if c["fact_type"] == "exit_load":
        print(f"{c['scheme_id']}: words={len(c['text'].split())} text={c['text']!r}")

print("\n=== PROCESS CHUNKS ===")
for c in chunks:
    if c["fact_type"] == "process":
        print(f"{c['scheme_id']}: words={len(c['text'].split())} text={c['text']!r}")

print("\n=== TOTAL CORPUS SIZE ===")
print(
    f"total_chars={sum(lens_chars)} total_words={sum(lens_words)} "
    f"est_tokens={round(sum(lens_words) * 1.3)}"
)

# How many would split under 300-500 token strategy?
would_split_400 = sum(1 for t in lens_tok_c if t > 400)
would_split_128 = sum(1 for t in lens_tok_c if t > 128)
print(f"chunks_over_400_tok_chars4={would_split_400}")
print(f"chunks_over_128_tok_chars4={would_split_128}")
print(f"chunks_under_64_tok_chars4={sum(1 for t in lens_tok_c if t < 64)}")
print(f"chunks_under_32_tok_chars4={sum(1 for t in lens_tok_c if t < 32)}")
