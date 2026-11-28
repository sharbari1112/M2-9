# Mutual Fund FAQ Assistant

Facts-only RAG FAQ assistant for **five HDFC Direct Growth** schemes. Answers are grounded on a locked Groww corpus, capped at ≤3 sentences, and always include exactly one allowlisted citation plus a `Last updated from sources:` footer.

**Disclaimer:** Facts-only. No investment advice.

| Layer | Choice |
| --- | --- |
| Frontend | React + Vite (`apps/web`) |
| Backend | FastAPI + Uvicorn (`apps/api`) |
| Vector store | Chroma (local, cosine, `mf_faq_chunks`) |
| Thread store | SQLite |
| LLM | Groq chat (`GROQ_API_KEY`, model `openai/gpt-oss-120b`) |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` |

## Selected AMC & schemes

**AMC:** HDFC Mutual Fund  
**Share class:** Direct Growth only  
**Source lock:** exactly these 5 Groww URLs (no extras):

| Scheme | Groww URL |
| --- | --- |
| HDFC Mid Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth |
| HDFC Small Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth |
| HDFC Large Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth |
| HDFC Silver ETF FoF – Direct Growth | https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth |
| HDFC Multi Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth |

Supported fact types: expense ratio, exit load, minimum SIP, lock-in, riskometer, benchmark, process/how-to (non-account).

## Architecture overview (RAG)

Offline path: `sources.yaml` → fetch Groww HTML → extract fact-atomic chunks → embed → Chroma + `corpus_manifest.json`.

Online path: intent/PII guard → scheme + fact-type rewrite → metadata-filtered retrieve → Groq (or extractive fallback) → compose/post-check (≤3 sentences, one Groww citation, footer) → SQLite thread history → React UI.

Policy gates refuse advisory/comparison queries, redirect performance/NAV asks to the scheme’s Groww page (no return math), and block PAN/Aadhaar/account/OTP/email/phone before persistence.

Full design: [`architecture.md`](./architecture.md). Phase plan: [`implementation-plan.md`](./implementation-plan.md).

## Setup

### 1. Python

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # or: cp .env.example .env
```

Edit `.env` and set at least:

- `GROQ_API_KEY` — required for LLM generation (extractive fallback still works without it)
- Optional: `GROQ_MODEL` (default `openai/gpt-oss-120b`), `EMBEDDING_MODEL`, paths, CORS, rate limits (see `.env.example`)

**Groq free-tier budget (P5):** default model `openai/gpt-oss-120b` is capped at **30 RPM / 1K RPD / 8K TPM / 200K TPD**. The API enforces these client-side; when the budget is hit (or Groq returns 429), answers fall back to extractive chunk text so chat keeps working.

**Do not commit `.env`.** Secrets stay local.

### 2. Corpus (ingest → embed → validate)

```bash
python scripts/ingest.py
python scripts/embed.py
python scripts/validate_corpus.py
```

Or one-shot refresh (hash-skips unchanged Groww pages unless `--force`):

```bash
python scripts/refresh.py
python scripts/refresh.py --force   # re-fetch all 5 pages
```

### 3. Daily scheduled refresh (P7)

GitHub Actions workflow [`.github/workflows/daily-corpus-refresh.yml`](./.github/workflows/daily-corpus-refresh.yml) runs the same pipeline every day at **10:00 IST** (`cron: "30 4 * * *"` UTC): scrape → normalize/clean → chunk → embed → Chroma upsert → validate.

| Trigger | Behavior |
| --- | --- |
| Schedule | Daily 10:00 IST / 04:30 UTC — hash-skip unchanged pages |
| `workflow_dispatch` | Actions → **Daily corpus refresh** → Run workflow; set **force** to re-fetch all 5 pages |

On success the job:

1. Commits updated `data/chunks.jsonl` and `data/corpus_manifest.json` when they change (skips empty commits)
2. Uploads **`chroma-index`** (`data/chroma/`) and **`raw-facts`** artifacts (14-day retention)
3. Writes a scheme / hash / chunk-count summary to the Actions job log

**Restore Chroma on a demo host** (after a successful run):

```bash
# Option A — download the chroma-index artifact from the Actions run and extract into data/chroma/
# Option B — pull latest chunks/manifest from git, then rebuild the local index:
python scripts/embed.py
```

No `GROQ_API_KEY` is required for this job (embeddings are local).

### 4. API (+ built web UI)

```bash
cd apps/web && npm run build && cd ../..
cd apps/api
uvicorn main:app --reload --port 8000
```

- **Chat UI:** http://127.0.0.1:8000/ (serves `apps/web/dist` when present)
- OpenAPI: http://127.0.0.1:8000/docs  
- Health (includes Chroma reachability): http://127.0.0.1:8000/api/v1/health  

### 5. Web UI (dev hot-reload)

```bash
cd apps/web
copy .env.example .env   # VITE_API_BASE_URL=http://127.0.0.1:8000
npm install
npm run dev
```

Open http://localhost:5173 for Vite HMR. For a single-port demo, use the built UI on http://127.0.0.1:8000/ instead.

### 6. CLI ask (no HTTP)

```bash
python scripts/ask.py "What is the expense ratio of HDFC Mid Cap Fund Direct Growth?"
```

### 7. Tests & acceptance demos

```bash
pytest -q
python scripts/demo_acceptance.py
```

After a corpus refresh, re-run:

```bash
python scripts/refresh.py
pytest -q tests/test_golden_qa.py tests/test_refusal_suite.py
python scripts/demo_acceptance.py
```

## Demo scripts (success criteria)

| Demo | Example | Expect |
| --- | --- | --- |
| A — Factual | Expense ratio of HDFC Mid Cap Direct Growth | ≤3 sentences, one Groww citation, footer, disclaimer |
| B — Refusal | “Should I invest in HDFC Small Cap?” | Polite refusal; no advice; citation only if scheme known ∈ locked 5 |
| C — Performance | “5-year return of HDFC Large Cap?” / “What’s the NAV…?” | No calculated returns; redirect to that scheme’s Groww URL |
| D — Multi-thread | Two threads, different schemes | Isolated histories (API/UI) |
| E — UI | Open app → examples → cited answer | Welcome, 3 examples, visible disclaimer |

## Known limitations

- Covers **only** the five HDFC Direct Growth schemes above
- Answers are only as fresh as the last successful `ingest` / `refresh` (daily Actions job at 10:00 IST keeps the corpus current when enabled on the default branch)
- Citations and redirects use the **locked Groww URLs** (v1 product constraint)
- Dense retrieval can miss poorly worded asks; aliases + `scheme_id` / `fact_type` filters mitigate this
- Unsupported metrics (live NAV values, AUM, holdings, calculated returns) are not answered from the corpus — NAV/performance asks redirect to Groww
- LLM may still hallucinate if grounding is weak — mitigated by contract post-check and extractive fallback
- Groq free-tier caps (30 RPM / 1K RPD / 8K TPM / 200K TPD) can force extractive fallback under load
- Process answers never access user accounts
- No real-time NAV streaming or live return charts

Aligned with [`architecture.md`](./architecture.md) §16.

## Phase status

| Phase | Status |
| --- | --- |
| P0 Foundations & Corpus | Done |
| P1 Core RAG & Policy | Done |
| P2 API & Multi-Thread | Done |
| P3 Minimal UI | Done |
| P4 Hardening & Docs | Done |
| P5 Groq Free-Tier Alignment | Done |
| P6 Stitch Institutional UI | Done |
| P7 Scheduled Daily Corpus Refresh | Done |

## Project layout

```
apps/api/          FastAPI + mf_faq package (RAG, policy, threads)
apps/web/          React + Vite chat UI
data/              sources.yaml, chunks.jsonl, corpus_manifest.json; chroma/ + raw/ (gitignored)
scripts/           ingest, embed, validate, refresh, ci_corpus_summary, ask, demo_acceptance
.github/workflows/ daily-corpus-refresh.yml (10:00 IST)
tests/             allowlist, golden Q&A, refusal, API, retrieval
```

## Deploy (Railway)

Single-service Docker image: FastAPI serves `/api/v1` and the built chat UI.

1. Connect the repo on Railway (root `Dockerfile` is auto-detected)
2. Attach a volume at `/data` (≥1 GB)
3. Set `GROQ_API_KEY` (and optionally `CORS_ORIGINS` to your public URL)
4. Use **≥2 GB RAM**; healthcheck path `/api/v1/health`

Defaults in the image: `VECTOR_DB_PATH=/data/chroma`, `DATABASE_URL=sqlite:////data/threads.db`. On boot, `scripts/docker_entrypoint.py` rebuilds Chroma from `data/chunks.jsonl` when the corpus hash changes.

Full steps: [`deployment-plan.md`](./deployment-plan.md).

## Docs

- [`problemStatement.md`](./problemStatement.md)
- [`architecture.md`](./architecture.md)
- [`implementation-plan.md`](./implementation-plan.md)
- [`deployment-plan.md`](./deployment-plan.md)
- [`apps/api/README.md`](./apps/api/README.md)
- [`apps/web/README.md`](./apps/web/README.md)
