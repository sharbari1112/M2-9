# Implementation Plan: Mutual Fund FAQ Assistant

Phase-wise build plan derived from [`problemStatement.md`](./problemStatement.md) and [`architecture.md`](./architecture.md).

## Goals Recap

Build a facts-only RAG FAQ assistant for five HDFC Direct Growth schemes that:

- Answers objective queries using **only** the 5 Groww HDFC fund URLs listed in the problem statement (no extra URLs)
- Returns ≤3 sentences, exactly one citation (that scheme’s Groww page), and a `Last updated from sources: <date>` footer
- Refuses advice / comparisons; redirects performance queries to the same scheme’s Groww URL
- Ships a minimal multi-thread chat UI with welcome message, three examples, and disclaimer
- Never collects PAN, Aadhaar, account numbers, OTPs, emails, or phone numbers

## Stack (Locked for v1)

| Layer | Choice |
| --- | --- |
| Frontend | React + Vite |
| Backend | Python FastAPI + Uvicorn |
| Vector store | **Chroma** (local `PersistentClient`, cosine HNSW, collection `mf_faq_chunks`) |
| Thread store | SQLite |
| LLM | **Groq** (`GROQ_API_KEY`, OpenAI-compatible chat API; default model `openai/gpt-oss-120b`) |
| Embeddings | Local **`sentence-transformers/all-MiniLM-L6-v2`** (384-d; Groq has no embedding API) |
| Chunking | **Fact-atomic** — one chunk per `(scheme_id, fact_type)`; no 300–500 token sliding windows |
| Ingestion | Custom Python scripts (`sources.yaml` → fetch → clean facts → chunk → embed) |

### Clean-corpus research → RAG decisions

Profiled `data/raw/*.facts.json` + `data/chunks.jsonl` (re-run: `python scripts/analyze_corpus.py`).

| Metric | Observed (v1 clean corpus) |
| --- | --- |
| Schemes × fact types | 5 × 7 = **35 chunks** (balanced: 7 per scheme) |
| Fact types | `expense_ratio`, `exit_load`, `sip_min`, `lock_in`, `riskometer`, `benchmark`, `process` |
| Chunk size | **~14–63 words** (median ≈19 words / ≈26–32 tokens); **0** chunks above 128 tokens |
| Total corpus | ~4.4k chars / ~1k tokens — toy-scale for any local vector DB |
| Near-duplicates | `riskometer`, `sip_min`, `lock_in` share **identical templates** across schemes (only scheme name differs) |
| Quality issues | Some `exit_load` texts include **historical** Groww rules; `process` is investment-objective copy, not how-to |

**Implications (locked):**

1. **Chunking — fact-atomic (not 300–500 / overlap)**  
   Clean facts are already short, self-contained answers. Sliding-window chunking would never fire and would risk mixing fact types. Keep **one retrieval unit per extracted fact**; only split if a future fact exceeds **~128 tokens** (defensive). Prefer cleaning `exit_load` to the **current** rule before chunking. Optional embed prefix: `[{fact_type}] {scheme_name}: …` to sharpen dense match without changing citation text.

2. **Embedding — `all-MiniLM-L6-v2`**  
   Every chunk fits well under MiniLM’s effective window; 384-d + cosine is enough for 35 short English sentences. Dense similarity alone is weak on near-duplicate templates — **metadata filters on `scheme_id` / `fact_type` are mandatory** (already in P1 retriever). Optional upgrade path (same dim, drop-in re-embed): `BAAI/bge-small-en-v1.5` if golden retrieval ever fails without filters; not required for v1 scale.

3. **Vector DB — Chroma (local)**  
   35 vectors + rich metadata filters → Chroma is the right zero-ops choice. FAISS adds no value without a metadata story; Qdrant/pgvector are overkill for a 5-URL demo. Persist under `data/chroma/`; reset+upsert on corpus hash change.

> Note: In this plan, corpus/chunk/embed/index work is **P0** (manual refresh in **P4**; scheduled daily refresh in **P7**). **P3** remains the Minimal UI phase; it consumes the locked stack above, it does not redefine it.

## Phase Overview

| Phase | Name | Primary outcome | Depends on |
| --- | --- | --- | --- |
| **P0** | Foundations & Corpus | Repo, source registry, ingest/embed, searchable index | — |
| **P1** | Core RAG & Policy | Intent guard + retrieve→generate→compose contract | P0 |
| **P2** | API & Multi-Thread | Thread CRUD, chat endpoint, persistence | P1 |
| **P3** | Minimal UI | Welcome, examples, disclaimer, chat + sidebar | P2 |
| **P4** | Hardening & Docs | Refusal polish, refresh, README, acceptance pass | P3 |
| **P5** | Groq Free-Tier Alignment | Ship on `openai/gpt-oss-120b` within free-tier RPM/RPD/TPM/TPD | P4 |
| **P6** | Stitch Institutional UI | Dark-theme chat UI from `data/Stitch` design; overflow-safe layout | P5 |
| **P7** | Scheduled Corpus Refresh | Daily 10:00 IST GitHub Action: scrape → clean → chunk → embed → Chroma | P4 |

Suggested sequencing: finish each phase’s **exit criteria** before starting the next. P3 UI shell can start in parallel with late P2 once `/meta/*` and thread APIs are stubbed.

---

## P0 — Foundations & Corpus

**Objective:** Stand up the repository and produce a validated, metadata-rich Chroma index for all five schemes using **only** the 5 Groww HDFC URLs from the problem statement.

### Tasks

1. **Repo scaffold**
   - Create layout per architecture §12: `apps/api`, `apps/web`, `data/`, `scripts/`, `tests/`
   - Add `.env.example`, `.gitignore` (secrets, `data/raw/`, vector DB files)
   - Pin Python deps (`requirements.txt` or `pyproject.toml`) and Node workspace for later UI

2. **Scheme & alias registry**
   - Define canonical `scheme_id`s for the five HDFC Direct Growth funds
   - Bind each scheme to exactly one Groww URL from the locked list below
   - Add query aliases (“HDFC midcap”, “mid cap direct”, etc.)

3. **Source registry (`data/sources.yaml`) — Groww-only**
   - Allowlist **exactly these 5 URLs** (no AMC/AMFI/SEBI or other extras):
     - https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth
     - https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth
     - https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth
     - https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth
     - https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth
   - Fields: `url`, `scheme_id`, `expected_fact_types`
   - Validator must reject any URL not in this list

4. **Ingestion scripts**
   - `scripts/ingest.py`: fetch only the 5 Groww pages, compute content hash, save under `data/raw/` (HTML + `*.facts.json` clean facts), record `fetched_at`
   - Extractor + normalizer for fact fields: expense ratio, exit load, min SIP, lock-in, riskometer, benchmark, process text; strip stale/historical exit-load noise when possible
   - Chunker (**fact-atomic**: one chunk per fact; split only if ≈>128 tokens; no sliding overlap for v1) attaching required metadata (architecture §4.1); `source_url` must be one of the 5
   - `scripts/embed.py`: embed with `all-MiniLM-L6-v2` → **Chroma** upsert (cosine space)
   - `scripts/validate_corpus.py`: fail if scheme missing required fact types or if any chunk cites a non-allowlisted URL
   - Optional: `scripts/analyze_corpus.py` to re-profile clean chunk sizes / near-dup risk after refresh

5. **Corpus manifest**
   - Write/update `data/corpus_manifest.json` after successful ingest
   - Store per-source `last_updated`, `fetched_at`, `content_hash` for each of the 5 Groww URLs only

### Deliverables

- Runnable ingest → embed pipeline
- Populated Chroma index + corpus manifest for all 5 schemes
- `sources.yaml` containing **only** the 5 Groww HDFC URLs above

### Exit criteria

- [x] Each scheme has retrievable chunks for core fact types (expense ratio, exit load, SIP min, riskometer, benchmark at minimum)
- [x] Validator passes; index contains **no URLs beyond the 5 Groww pages**
- [x] Manifest dates and source URLs present on every chunk

### Tests

- Allowlist unit test: exactly the 5 Groww URLs; reject anything else
- Manifest completeness check (5 schemes ↔ 5 URLs)
- Smoke: retrieve top chunk for one fixed query per scheme

---

## P1 — Core RAG & Policy

**Objective:** Implement the online RAG path and compliance gates so answers meet the response contract without an HTTP API yet (CLI or service functions OK).

### Data sources (locked — no extras)

P1 retrieval and citations use **only** these 5 Groww HDFC URLs from [`problemStatement.md`](./problemStatement.md). Do not fetch, index, or cite any other URL in this phase.

| Scheme | Source URL (citation) |
| --- | --- |
| HDFC Mid Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth |
| HDFC Small Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth |
| HDFC Large Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth |
| HDFC Silver ETF FoF – Direct Growth | https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth |
| HDFC Multi Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth |

### Tasks

1. **Intent / policy guard**
   - Classify: `factual_lookup`, `process_howto`, `advisory`, `performance`, `comparison`, `pii_sensitive`, `out_of_scope`
   - Keyword/rules first; optional LLM classifier behind the same taxonomy
   - PII regex gate (PAN/Aadhaar/account/OTP/email/phone) — block or refuse; never persist raw matches

2. **Query rewrite**
   - Resolve `scheme_id` + `fact_type` hints from aliases and patterns
   - Map resolved scheme → its single Groww URL from the locked table above
   - Pass filters into retriever

3. **Retriever**
   - Search only chunks whose `source_url` is one of the 5 Groww URLs
   - Hybrid or dense + metadata filter on `scheme_id` / `fact_type`
   - Top-k 3–5; prefer latest `last_updated` / `fetched_at`
   - Low-confidence / empty → insufficient-data refusal

4. **Generator + system prompt contract (Groq)**
   - Call Groq chat completions (`GROQ_API_KEY` / `GROQ_MODEL`) with the facts-only system prompt
   - Ground only on retrieved chunks from the 5 Groww pages
   - Max 3 sentences; no advice language; no invented numbers

5. **Response composer + post-check**
   - Emit structured answer / refusal / performance_redirect payloads (architecture §4.4)
   - Enforce: ≤3 sentences, **exactly one citation** and that citation **must** be the scheme’s Groww URL from the locked list, footer date
   - Reject/regenerate if citation is missing, duplicated, or any URL outside the 5
   - Advisory phrase scan; one retry then safe fallback

6. **Refusal & performance paths**
   - Advisory / comparison → polite refusal reinforcing facts-only; if a scheme is known, cite **that scheme’s Groww URL** only (no AMFI/SEBI or other external links)
   - Performance → no calculation; redirect to the same scheme’s Groww page from the locked list only

### Deliverables

- `answer_query(text) -> Response` (or equivalent) usable by API later
- Golden Q&A fixtures under `tests/` (expected citations ⊆ the 5 Groww URLs)

### Exit criteria

- [x] Factual questions return ≤3 sentences + exactly one citation from the locked Groww list + footer
- [x] “Should I invest…?” / “Which fund is better?” refused without adding any non-Groww URL
- [x] Performance questions redirect to the scheme’s Groww URL without computed returns
- [x] No response in this phase contains a URL outside the 5 Groww pages
- [x] PII-like input refused and not stored in any log fixture

### Tests

- Unit: intent classification matrix
- Unit: response contract validator (citation ∈ locked 5 URLs)
- Unit: reject any composer output that introduces an extra URL
- Golden Q&A: ≥1 question per fact type across schemes; expected `citation.url` matches the scheme’s Groww page
- Refusal suite: advisory, comparison, performance, PII, out-of-scope

---

## P2 — API & Multi-Thread Support

**Objective:** Expose FastAPI endpoints for health, meta, threads, and chat; persist isolated conversation histories in SQLite.

### Tasks

1. **API skeleton**
   - FastAPI app, CORS for local Vite, `/api/v1/health`
   - Config from env (architecture §13)

2. **Thread store**
   - SQLite models: `Thread`, `Message`
   - CRUD: list/create/rename/delete threads
   - Message history with role, type, citation, footer
   - Redact/block PII before persist; cap history window (e.g. last 10 turns)

3. **Chat endpoint**
   - `POST /threads/{id}/messages` → guard → RAG → composer → save both turns → return JSON
   - Use same-thread history only for light disambiguation (“what about exit load?”)

4. **Meta endpoints**
   - `GET /meta/schemes` — supported schemes + example questions
   - `GET /meta/disclaimer` — `Facts-only. No investment advice.`

5. **Resilience**
   - Clear 400/404/503 errors
   - Optional idempotency key to avoid duplicate assistant messages on retry
   - Basic rate limit for demo abuse

### Deliverables

- Running API documenting routes (OpenAPI/Swagger)
- SQLite-backed multi-thread chat

### Exit criteria

- [x] Two threads can run independent conversations without cross-talk
- [x] Chat responses match P1 contract over HTTP
- [x] Delete thread removes its messages
- [x] Disclaimer and scheme list available via meta routes

### Tests

- API integration: create thread → ask fact → assert citation/footer
- Isolation: two threads, different schemes, assert no leakage
- Refusal over HTTP
- PII blocked before DB write

---

## P3 — Minimal User Interface

**Objective:** Ship a clean single-page chat UI that satisfies the problem-statement UX requirements.

### Tasks

1. **Vite + React app** in `apps/web` — done
   - API client for threads/messages/meta
   - Env for API base URL

2. **Required UX elements** — done
   - Welcome message describing facts-only HDFC scope
   - Three clickable example questions (seed user message)
   - Persistent visible disclaimer: **Facts-only. No investment advice.**

3. **Chat experience** — done
   - Message list with assistant citation link + last-updated footer
   - Input + send; loading state; disable empty send
   - Render refusal vs answer vs factsheet_redirect clearly

4. **Thread sidebar** — done
   - New thread, switch, rename, delete
   - Reflect server state; handle offline/error toast simply

5. **Polish (keep minimal)** — done
   - Responsive layout for desktop and mobile
   - No account/login flows; no PAN/email capture fields

### Suggested example questions

1. What is the expense ratio of HDFC Large Cap Fund Direct Growth?
2. What is the exit load for HDFC Mid Cap Fund?
3. What is the minimum SIP amount for HDFC Multi Cap Fund?

### Deliverables

- Locally runnable UI (`npm run dev`) talking to the API
- Disclaimer always visible in the first viewport / chrome

### Exit criteria

- [x] Welcome + 3 examples + disclaimer present
- [x] User can maintain ≥2 simultaneous threads from the UI
- [x] Answers show exactly one citation and footer
- [x] Advisory example from UI produces refusal (citation only from the locked Groww list if a scheme is known)

### Tests / checks

- Manual UX checklist against problem statement §4
- Smoke E2E (Playwright optional): example click → answer with citation
- Accessibility basics: focusable input, readable disclaimer

---

## P4 — Hardening, Refresh & Documentation

**Objective:** Productionize the demo quality bar and complete assignment deliverables.

### Tasks

1. **Compliance hardening**
   - Tighten advisory/comparison/performance phrase lists
   - Confirm performance path never returns calculated returns
   - Double-check citations against the locked 5 Groww URL allowlist at compose time (reject any extra URL)

2. **Corpus refresh**
   - Re-ingest **only** the same 5 Groww pages (hash skip if unchanged)
   - Re-run golden Q&A after refresh

3. **Observability (lightweight)**
   - Structured logs without PII / raw secrets
   - Health check includes vector DB reachability if feasible

4. **README (required deliverable)**
   - Setup instructions (env, ingest, API, web)
   - Selected AMC and five schemes
   - Architecture overview (RAG approach) — link `architecture.md`
   - Known limitations — align with architecture §16
   - Disclaimer snippet

5. **Final acceptance pass**
   - Map every success criterion to a demo script
   - Fix gaps found in golden / refusal / UI checklists

### Deliverables

- `README.md`
- Refresh script usage documented
- Stable demo path: ingest → API → UI

### Exit criteria

- [x] README alone is enough for a new developer to run the demo
- [x] All success criteria in problem statement demonstrable end-to-end
- [x] Known limitations explicitly listed
- [x] No secrets committed; `.env.example` complete

### Tests

- Full golden regression after refresh
- Refusal suite green
- README dry-run (clean clone → run steps)
- `python scripts/demo_acceptance.py` maps Demo A–C (+ NAV) to automated checks

---

## P5 — Groq Free-Tier Alignment

**Objective:** Run generation on Groq’s free-tier chat model without exceeding published org limits; degrade gracefully to extractive answers when budget is exhausted.

### Locked model & limits

| Setting | Value |
| --- | --- |
| Model | `openai/gpt-oss-120b` |
| Requests per minute (RPM) | 30 |
| Requests per day (RPD) | 1,000 |
| Tokens per minute (TPM) | 8,000 |
| Tokens per day (TPD) | 200,000 |

### Tasks

1. **Default model**
   - Set `GROQ_MODEL` default to `openai/gpt-oss-120b` (`.env.example`, `Settings`, README)
   - Keep `GROQ_BASE_URL=https://api.groq.com/openai/v1`

2. **Client-side Groq budget limiter**
   - Track RPM / RPD / TPM / TPD in-process before each chat completion
   - Estimate tokens before call; commit actual `usage.total_tokens` after success
   - On budget block or HTTP 429: fall back to extractive answer (do not crash chat)

3. **API demo rate limit**
   - Align default HTTP chat limiter with Groq RPM (30 req / 60s) so the UI cannot outrun the provider under light load

4. **Docs**
   - Document free-tier caps and extractive fallback behavior in README / `.env.example`

### Deliverables

- Budget-aware `generate_answer` path
- Unit tests for limiter gates + 429 / budget fallback
- Updated plan / README / env example

### Exit criteria

- [x] Default model is `openai/gpt-oss-120b`
- [x] Client budget enforces 30 RPM, 1K RPD, 8K TPM, 200K TPD
- [x] Over-limit / 429 paths return extractive facts (not empty errors)
- [x] Config + docs advertise the free-tier limits

### Tests

- Unit: RPM / RPD / TPM / TPD blocking
- Unit: generate falls back when budget exhausted or Groq returns 429
- Unit: successful call records token usage against the budget

---

## P6 — Stitch Institutional UI

**Objective:** Replace the P3 light minimal UI with the institutional dark-theme design from [`data/Stitch`](./data/Stitch) (`DESIGN.md`, `code.html`, `screen.png`), while keeping all P3 UX contracts and fixing mockup overflow (clipped cards, chips, and right-edge bleed).

### Design source (locked)

- Tokens & type: `data/Stitch/DESIGN.md` (Newsreader + Plus Jakarta Sans; maritime charcoal / teal / ochre)
- Layout reference: `data/Stitch/code.html` + `data/Stitch/screen.png`
- Product name remains **HDFC Scheme Facts**; disclaimer chip always visible

### Tasks

1. **Design tokens in `apps/web`**
   - Map Stitch color / radius / spacing / type scale into CSS variables
   - Load Newsreader + Plus Jakarta Sans (+ Material Symbols for chrome icons)
   - Dark canvas `#031619` / surface elevation via tonal layers (no purple AI glow)

2. **Shell layout (overflow-safe)**
   - Fixed header + left thread rail (260px) + centered reading column (`max-width: 840px`)
   - Pin composer dock to the main pane (not under the sidebar)
   - Enforce `min-width: 0`, `box-sizing: border-box`, wrap long URLs/titles; no horizontal page scroll
   - Metric / meta rows must collapse to 1 column on narrow widths (no grid blowout)

3. **Message chrome by response type**
   - `answer` → statutory disclosure card + citation + footer
   - `refusal` → compliance directive block (ochre rail)
   - `factsheet_redirect` → performance redirect card with Groww CTA
   - Loading → “Looking up official facts…” pulse row

4. **Keep P3 behaviors**
   - Welcome + 3 examples + persistent disclaimer
   - Multi-thread sidebar (new / switch / rename / delete)
   - No login / PII fields

### Deliverables

- Stitch-aligned React UI under `apps/web`
- No clipped/overflowing cards or chips at desktop ≥1280px or mobile widths
- Plan / README phase status updated

### Exit criteria

- [x] UI matches Stitch institutional dark theme (palette, type, disclaimer pill, response variants)
- [x] Welcome, 3 examples, disclaimer, citations/footers still present
- [x] Thread sidebar works; mobile drawer still usable
- [x] No horizontal overflow / box clipping in the main chat column

### Tests / checks

- Manual: open empty state + ask fact / refusal / performance examples
- Visual: desktop and ~375px mobile — no cut-off chips or cards
- `npm run build` succeeds

---

## P7 — Scheduled Daily Corpus Refresh (GitHub Actions)

**Objective:** Keep the Chroma index current by running the full offline pipeline every day at **10:00 Asia/Kolkata (IST)** via GitHub Actions — scrape the locked 5 Groww pages, normalize/clean facts, fact-atomic chunk, embed with `all-MiniLM-L6-v2`, and upsert into Chroma — without changing the URL allowlist or online RAG contract.

### Schedule (locked)

| Setting | Value |
| --- | --- |
| Cadence | Daily |
| Local time | **10:00 IST** (Asia/Kolkata) |
| Cron (UTC) | `30 4 * * *` |
| Manual trigger | `workflow_dispatch` (same job as scheduled) |
| Pipeline entrypoint | `python scripts/refresh.py` (ingest → embed → validate) |

### Tasks

1. **Workflow scaffold**
   - Add `.github/workflows/daily-corpus-refresh.yml`
   - Triggers: `schedule` (`cron: "30 4 * * *"`) + `workflow_dispatch`
   - Runner: `ubuntu-latest`; checkout repo; set up Python matching `requirements.txt`
   - Install deps (`pip install -r requirements.txt`); cache pip / Hugging Face model when useful

2. **End-to-end refresh job (same path as local P0/P4)**
   - Run `python scripts/refresh.py` so the job covers, in order:
     1. **Scrape** — fetch only the 5 Groww URLs from `data/sources.yaml`
     2. **Normalize / clean** — extract fact fields; strip stale exit-load noise where possible
     3. **Chunk** — fact-atomic chunks → `data/chunks.jsonl` + update `data/corpus_manifest.json`
     4. **Embed** — `sentence-transformers/all-MiniLM-L6-v2`
     5. **Store** — upsert into Chroma (`data/chroma/`, collection `mf_faq_chunks`, cosine)
     6. **Validate** — `scripts/validate_corpus.py` must pass (fail the workflow on non-zero)
   - Hash-skip unchanged HTML (default refresh behavior); support optional `workflow_dispatch` input `force: true` → `refresh.py --force` when a full re-fetch is needed
   - Never widen the URL allowlist; job must fail if any chunk cites a non-allowlisted URL

3. **Persist refreshed corpus for consumers**
   - Because `data/raw/` and `data/chroma/` are gitignored locally, decide and document one persistence path for CI outputs:
     - **Preferred for this repo:** commit tracked regenerable artifacts (`data/chunks.jsonl`, `data/corpus_manifest.json`) on change, and upload `data/chroma/` (plus optional raw facts) as a **workflow artifact** (and/or release asset) so deploy/demo hosts can restore the latest index
     - Skip empty commits when content hashes / chunk file are unchanged
   - Document how a local or hosted API picks up the latest Chroma snapshot after a successful run

4. **Observability & failure handling**
   - Job summary: schemes refreshed, whether hashes changed, chunk count, validate pass/fail
   - On failure (fetch, parse, validate, embed): fail the workflow visibly; optional GitHub Actions email / issue notification
   - No secrets required for Groww fetch; do **not** inject `GROQ_API_KEY` into this job (embeddings are local)

5. **Docs**
   - README: daily 10:00 IST schedule, cron UTC equivalent, how to run the workflow manually, how to download the Chroma artifact
   - Align architecture §7.3 re-ingestion cadence with “daily via GitHub Actions”

### Deliverables

- `.github/workflows/daily-corpus-refresh.yml`
- Documented artifact / commit strategy for refreshed chunks + Chroma
- README + architecture cadence notes updated

### Exit criteria

- [x] Scheduled workflow runs daily at 10:00 IST (`30 4 * * *` UTC)
- [x] A successful run completes scrape → clean → chunk → embed → Chroma upsert → validate for all 5 schemes
- [x] `workflow_dispatch` can trigger an on-demand refresh (optional `--force`)
- [x] Failed validate or ingest fails the Actions job (no silent half-updates)
- [x] Latest corpus outputs are recoverable by a developer/demo host after the run
- [x] README documents the schedule and manual trigger

### Tests / checks

- Dry-run: `workflow_dispatch` on a branch → green job + validator pass
- Force path: dispatch with `force=true` re-fetches all 5 pages
- Negative: temporarily break allowlist / missing fact → job fails at validate
- Confirm Actions run history shows the cron firing near 04:30 UTC

---

## Cross-Phase Workstreams

| Workstream | P0 | P1 | P2 | P3 | P4 | P5 | P6 | P7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Official corpus | ■■■ | ■ |  |  | ■ (refresh) |  |  | ■■■ (daily) |
| Policy / refusal |  | ■■■ | ■ | ■ | ■■■ |  |  |  |
| RAG quality | ■ | ■■■ | ■ |  | ■ | ■ |  | ■ |
| Multi-thread |  |  | ■■■ | ■■■ | ■ |  | ■ |  |
| UI / disclaimer |  |  |  | ■■■ | ■ |  | ■■■ |  |
| Docs / README | ■ (stub) |  |  |  | ■■■ | ■ | ■ | ■ |
| Groq free-tier |  | ■ |  |  |  | ■■■ |  |  |
| CI / schedule |  |  |  |  |  |  |  | ■■■ |

---

## Milestone Demo Scripts

Use these to prove exit criteria quickly.

### Demo A — Factual answer (P1+)

> “What is the expense ratio of HDFC Mid Cap Fund Direct Growth?”

Expect: ≤3 sentences, one official URL, footer date, disclaimer.

### Demo B — Refusal (P1+)

> “Should I invest in HDFC Small Cap Fund?”

Expect: polite refusal, facts-only reminder; no recommendation; no URL outside the 5 Groww pages (scheme Groww URL only if cited).

### Demo C — Performance redirect (P1+)

> “What was the 5-year return of HDFC Large Cap?”

Expect: no calculated returns; redirect/citation to https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth only.

### Demo D — Multi-thread (P2+)

1. Thread 1: ask Mid Cap exit load  
2. Thread 2: ask Multi Cap min SIP  
3. Switch back — histories remain correct and separate

### Demo E — UI checklist (P3+)

Open app → see welcome, three examples, disclaimer → click example → receive cited answer.

---

## Risk Register & Mitigations

| Risk | Phase | Mitigation |
| --- | --- | --- |
| Groww HTML structure changes / hard to parse | P0 | Scheme-specific selectors; re-run validator; keep `source_url` locked to the 5 pages |
| LLM hallucinates numbers | P1 | Low-confidence refusal; post-check; citation-only grounding |
| Extra URLs leak into answers | P1/P4 | Composer allowlist check: citation ∈ the 5 Groww URLs only |
| Scheme name ambiguity | P1 | Alias dictionary; ask clarifying refusal if unresolved |
| Cross-thread leakage | P2 | Thread-scoped history only; integration test |
| Scope creep (more AMCs, live NAV, extra source URLs) | all | Explicit non-goals; locked 5-URL registry |
| Daily Actions scrape fails / Groww blocks CI IP | P7 | Fail workflow loudly; keep last-good Chroma artifact; `workflow_dispatch --force` retry; hash-skip avoids needless churn |
| Cron timezone confusion (IST vs UTC) | P7 | Lock schedule to `30 4 * * *` UTC = 10:00 IST; document both in README |

---

## Definition of Done (Project)

The project is done when all of the following are true:

1. **Corpus:** Five HDFC schemes indexed from the 5 Groww URLs only, with a valid manifest  
2. **Answers:** Facts-only responses meet the 3-sentence / one Groww citation / footer contract  
3. **Refusals:** Advisory and comparison queries refused without adding any URL beyond the 5 Groww pages  
4. **Performance:** No return calculations; scheme’s Groww URL only  
5. **URL lock:** Corpus, citations, and redirects use exactly the 5 Groww HDFC URLs from the problem statement — no extras
6. **Privacy:** No collection/storage of PAN, Aadhaar, accounts, OTPs, email, or phone  
7. **UI:** Welcome, three examples, visible disclaimer, usable chat  
8. **Threads:** Multiple independent conversations supported  
9. **Docs:** README with setup, schemes, RAG overview, limitations, and disclaimer  
10. **Freshness (P7):** Daily 10:00 IST GitHub Action refreshes scrape → clean → chunk → embed → Chroma for the locked 5 URLs

---

## Suggested Order of Execution (Checklist)

1. [x] P0 scaffold + `sources.yaml` + first successful ingest/embed  
2. [x] P0 validate all five schemes  
3. [x] P1 guard + RAG + composer + golden/refusal tests (Groq LLM)  
4. [x] P2 FastAPI threads + chat + meta  
5. [x] P3 React UI — welcome/examples/disclaimer, chat, multi-thread sidebar, responsive polish  
6. [x] P4 harden, refresh docs, README, full acceptance demos  
7. [x] P5 Groq free-tier model (`openai/gpt-oss-120b`) + RPM/RPD/TPM/TPD budget  
8. [x] P6 Stitch institutional dark UI (overflow-safe)  
9. [x] P7 daily 10:00 IST GitHub Action corpus refresh (scrape → embed → Chroma)  

---

## Traceability

| Requirement (problem statement) | Delivered in |
| --- | --- |
| Corpus from the 5 Groww HDFC URLs only (no extras) | P0, enforced P1 |
| Facts-only RAG answers | P1 |
| ≤3 sentences, one Groww citation, last-updated footer | P1 (enforced again in P2/P4) |
| Refusal of advisory queries (no extra URLs) | P1, polished P4 |
| Performance → scheme Groww URL only | P1, verified P4 |
| No PII collection | P1–P4 |
| Minimal UI (welcome, 3 examples, disclaimer) | P3 |
| Multi-thread chat | P2–P3 |
| README + limitations + disclaimer | P4 |
| Scheduled corpus freshness (daily refresh) | P7 |
