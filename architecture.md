# Architecture: Mutual Fund FAQ Assistant (Facts-Only Q&A)

## 1. Purpose

This document defines the system architecture for a lightweight, facts-only RAG assistant that answers objective mutual fund queries for selected HDFC schemes, using Groww fund pages as the product reference context and official public sources (AMC / AMFI / SEBI) as the sole knowledge base.

Design priorities:

1. Accuracy over fluency
2. Strict facts-only compliance
3. Single, verifiable citation per answer
4. Minimal UI with multi-thread chat support
5. No collection of personal or financial identifiers

---

## 2. High-Level System View

```
┌─────────────────────────────────────────────────────────────────┐
│                        Client (Web UI)                          │
│  Welcome · Example questions · Disclaimer · Multi-thread chat   │
└───────────────────────────────┬─────────────────────────────────┘
                                │ HTTPS (JSON)
┌───────────────────────────────▼─────────────────────────────────┐
│                      Application API Layer                       │
│         Auth-light · Thread CRUD · Chat · Health checks          │
└───────┬───────────────────────┬─────────────────┬───────────────┘
        │                       │                 │
┌───────▼────────┐    ┌─────────▼────────┐   ┌────▼─────────────┐
│ Intent / Policy │    │   RAG Orchestrator│   │ Thread Store     │
│ Guard           │    │   (retrieve→gen)  │   │ (in-memory/DB)   │
└───────┬────────┘    └─────────┬────────┘   └──────────────────┘
        │                       │
        │             ┌─────────▼────────┐
        │             │ Vector Store +   │
        │             │ Chunk Metadata   │
        │             └─────────┬────────┘
        │                       │
┌───────▼───────────────────────▼─────────────────────────────────┐
│                     Response Composer                            │
│  ≤3 sentences · exactly 1 citation · last-updated footer         │
│  Refusal template · performance → factsheet-only redirect        │
└─────────────────────────────────────────────────────────────────┘
```

Offline / batch path (corpus build):

```
Source URLs / PDFs  →  Scraper / Ingestor  →  Cleaner / Chunker
        →  Embedder  →  Vector Index  →  Corpus Manifest (dates, URLs)
```

---

## 3. Selected Scope (v1)

### 3.1 AMC and Schemes

| Scheme | Reference URL |
| --- | --- |
| HDFC Mid Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth |
| HDFC Small Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth |
| HDFC Large Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth |
| HDFC Silver ETF FoF – Direct Growth | https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth |
| HDFC Multi Cap Fund – Direct Growth | https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth |

Groww pages are used for product discovery and field mapping (what retail users ask about). **Indexed knowledge must come from official sources** linked from those pages or published by HDFC AMC / AMFI / SEBI (SID, KIM, factsheets, scheme documents, educational pages).

### 3.2 Supported Fact Types

| Fact type | Example question |
| --- | --- |
| Expense ratio | What is the expense ratio of HDFC Mid Cap Direct Growth? |
| Exit load | What is the exit load for HDFC Small Cap Fund? |
| Minimum SIP | What is the minimum SIP amount? |
| Lock-in (ELSS / applicable schemes) | Is there a lock-in period? |
| Riskometer | What is the riskometer classification? |
| Benchmark | What is the benchmark index? |
| Process / how-to (non-account) | How do I download statements or capital gains reports? |

### 3.3 Explicit Non-Goals (v1)

- Portfolio advice, fund ranking, “which is better”
- Return / CAGR calculation or performance comparison
- Account login, KYC, OTP, or statement download on behalf of the user
- Scraping or indexing third-party blogs / aggregators as knowledge

---

## 4. Logical Components

### 4.1 Ingestion Pipeline (Batch)

| Step | Responsibility |
| --- | --- |
| Source registry | Curated list of official URLs / PDFs per scheme, with `source_type` (`sid`, `kim`, `factsheet`, `amfi`, `sebi`, `amc_page`) |
| Fetcher | Download HTML/PDF; record HTTP status, content hash, fetch timestamp |
| Extractor | Parse structured fields (expense ratio, exit load, SIP min, benchmark, riskometer) and narrative sections |
| Normalizer | Canonical scheme IDs, units, date formats; strip marketing fluff |
| Chunker | Split into retrieval units (~300–500 tokens) with overlap; attach metadata |
| Embedder | Generate embeddings for each chunk |
| Indexer | Upsert into vector store; update corpus manifest |
| Validator | Fail ingestion if required fields missing or source is non-official |

**Chunk metadata (required):**

```json
{
  "chunk_id": "hdfc-midcap-er-001",
  "scheme_id": "hdfc-mid-cap-fund-direct-growth",
  "scheme_name": "HDFC Mid Cap Fund - Direct Growth",
  "fact_type": "expense_ratio",
  "source_url": "https://...",
  "source_type": "factsheet",
  "source_title": "HDFC Mid Cap Fund Factsheet",
  "last_updated": "2026-11-01",
  "fetched_at": "2026-11-26T05:30:00Z",
  "content_hash": "sha256:..."
}
```

### 4.2 Intent & Policy Guard (Online, Pre-RAG)

Runs **before** retrieval. Classifies each user message into:

| Intent | Action |
| --- | --- |
| `factual_lookup` | Continue to RAG |
| `process_howto` | Continue to RAG (process docs / official help pages only) |
| `advisory` | Refuse with educational AMFI/SEBI link |
| `performance` | Do not compute; return factsheet link only |
| `comparison` | Refuse (no fund ranking) |
| `pii_sensitive` | Refuse; do not echo or store identifiers |
| `out_of_scope` | Refuse politely |

Detection strategy (lightweight, layered):

1. Rule / keyword patterns (should I invest, better fund, returns last 5 years, PAN, Aadhaar, OTP, …)
2. Optional small classifier or LLM intent call with a fixed taxonomy
3. Hard blocklist for PII patterns (never persist matches)

### 4.3 RAG Orchestrator

```
User query
  → Intent guard
  → Query rewrite (scheme resolution + fact_type hint)
  → Retriever (top-k with metadata filters)
  → Groundedness check (enough evidence?)
  → Generator (facts-only system prompt)
  → Response composer (length, citation, footer)
  → Policy post-check
  → Persist turn to thread store
```

#### Query rewrite

Map natural language to structured retrieval filters:

- `scheme_id` (from aliases: “HDFC midcap”, “mid cap direct”, …)
- `fact_type` (expense_ratio, exit_load, sip_min, …)
- Free-text query for semantic search

#### Retrieval

- Hybrid preferred: dense similarity + metadata filter on `scheme_id` / `fact_type`
- Top-k: 3–5 chunks
- Prefer latest `last_updated` / `fetched_at` when duplicates exist
- If no chunk passes similarity / filter threshold → “insufficient official data” refusal

#### Generation constraints (system prompt contract)

- Use **only** retrieved chunk text
- Max **3 sentences** of answer body
- **Exactly one** citation URL (primary chunk’s `source_url`)
- Append footer: `Last updated from sources: <YYYY-MM-DD>`
- Never invent numbers, dates, or processes
- Never give buy/sell/hold or comparative advice

#### Post-check

- Sentence count ≤ 3 (body only)
- Exactly one URL in citation field
- Footer present
- Advisory phrase scan (recommend, should invest, better than, …)
- If post-check fails → regenerate once with stricter prompt, else safe fallback refusal

### 4.4 Response Composer

Canonical success payload:

```json
{
  "thread_id": "thr_abc",
  "message_id": "msg_123",
  "type": "answer",
  "text": "The TER of HDFC Mid Cap Fund Direct Growth is X%. Exit load and other charges are documented in the scheme factsheet.",
  "citation": {
    "url": "https://official-source.example/factsheet.pdf",
    "title": "HDFC Mid Cap Fund Factsheet"
  },
  "footer": "Last updated from sources: 2026-11-01",
  "disclaimer": "Facts-only. No investment advice."
}
```

Canonical refusal payload:

```json
{
  "type": "refusal",
  "text": "I can only share facts from official sources and cannot provide investment advice or fund comparisons.",
  "education_link": {
    "url": "https://www.amfiindia.com/investor-corner",
    "title": "AMFI Investor Education"
  },
  "disclaimer": "Facts-only. No investment advice."
}
```

Performance query variant:

```json
{
  "type": "factsheet_redirect",
  "text": "I cannot calculate or compare returns. Please refer to the official scheme factsheet for performance figures.",
  "citation": { "url": "https://...", "title": "Official Factsheet" },
  "footer": "Last updated from sources: 2026-11-01",
  "disclaimer": "Facts-only. No investment advice."
}
```

### 4.5 Thread Manager

Supports multiple independent conversations:

| Entity | Fields |
| --- | --- |
| `Thread` | `id`, `title`, `created_at`, `updated_at`, `example_seeded` |
| `Message` | `id`, `thread_id`, `role` (`user` \| `assistant` \| `system`), `content`, `type`, `citation`, `footer`, `created_at` |

Rules:

- Threads are isolated; retrieval does **not** mix conversation history into other threads
- History is used only for short-context disambiguation within the same thread (e.g., “what about exit load?” after a scheme was named)
- Do not store PAN, Aadhaar, account numbers, OTPs, emails, or phone numbers; redact if detected before persist
- Optional: cap history window (e.g., last 10 turns) to keep prompts small

### 4.6 Web UI (Minimal)

Single-page chat experience:

1. **Header / brand area** — product name + persistent disclaimer: *Facts-only. No investment advice.*
2. **Welcome message** — short intro of scope (HDFC schemes, facts only)
3. **Three example questions** — clickable chips that seed a new user message
4. **Thread sidebar** — create / switch / rename / delete threads
5. **Chat pane** — messages with citation link + last-updated footer
6. **Input** — text box + send; disable on empty; show loading state during RAG

Suggested example questions:

1. What is the expense ratio of HDFC Large Cap Fund Direct Growth?
2. What is the exit load for HDFC Mid Cap Fund?
3. What is the minimum SIP amount for HDFC Multi Cap Fund?

---

## 5. Recommended Tech Stack (Lightweight)

| Layer | Choice | Rationale |
| --- | --- | --- |
| Frontend | React + Vite (or Next.js App Router) | Fast minimal UI, easy multi-thread state |
| Backend API | FastAPI (Python) or Node (Express/Fastify) | Simple JSON APIs; Python preferred if using LangChain/LlamaIndex |
| RAG framework | LlamaIndex or LangChain (thin wrapper) | Keep custom policy logic outside the framework |
| Embeddings | OpenAI `text-embedding-3-small` or local `bge-small` | Cost vs offline trade-off |
| LLM | GPT-4.1-mini / Claude Haiku-class (facts-constrained) | Short answers; strong instruction following |
| Vector store | Chroma (local) or FAISS for v1; Qdrant/pgvector later | Zero-ops for prototype |
| Thread store | SQLite / Postgres JSON tables | Durable multi-thread; SQLite fine for demo |
| Ingestion | Custom scripts + BeautifulSoup / pypdf | Controlled official corpus |
| Config | `.env` for keys; YAML for source registry | Separates secrets from corpus list |

**v1 preference:** Python FastAPI + Chroma + SQLite + React, to keep the RAG path and ingestion in one language.

---

## 6. API Design

Base path: `/api/v1`

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Liveness |
| `GET` | `/threads` | List threads |
| `POST` | `/threads` | Create thread (optional title) |
| `PATCH` | `/threads/{id}` | Rename thread |
| `DELETE` | `/threads/{id}` | Delete thread + messages |
| `GET` | `/threads/{id}/messages` | Message history |
| `POST` | `/threads/{id}/messages` | Send user message; returns assistant reply |
| `GET` | `/meta/schemes` | Supported schemes + example questions |
| `GET` | `/meta/disclaimer` | Static disclaimer text |

### `POST /threads/{id}/messages`

Request:

```json
{
  "content": "What is the expense ratio of HDFC Mid Cap Fund Direct Growth?"
}
```

Response: composed answer / refusal object (see §4.4), plus persisted `message_id`s for user and assistant turns.

Errors:

- `400` empty content / PII blocked before processing
- `404` unknown thread
- `422` unsupported scheme with no resolvable entity (optional soft refusal instead)
- `503` LLM / vector store unavailable

---

## 7. Data & Corpus Architecture

### 7.1 Source Policy

Allowed:

- HDFC AMC official site pages and PDFs (SID, KIM, factsheet, addenda)
- AMFI educational / scheme-related official pages
- SEBI investor education / circulars when relevant to process facts

Disallowed as indexed knowledge:

- Groww editorial/blog content (Groww URLs may be used only as discovery references in docs, not as citation sources unless they merely mirror official fields—prefer linking the AMC factsheet instead)
- Moneycontrol, Value Research blogs, YouTube, social posts, unpaid aggregators

### 7.2 Corpus Manifest

`data/corpus_manifest.json` (or YAML) tracks every indexed source:

```yaml
schemes:
  - scheme_id: hdfc-mid-cap-fund-direct-growth
    display_name: HDFC Mid Cap Fund - Direct Growth
    sources:
      - url: https://www.hdfcfund.com/.../factsheet.pdf
        source_type: factsheet
        last_updated: 2026-11-01
        fetched_at: 2026-11-26T05:30:00Z
```

The UI footer date is derived from the **cited chunk’s** `last_updated` (fallback: `fetched_at` date).

### 7.3 Re-ingestion Cadence

- **Daily** scheduled job via GitHub Actions at **10:00 IST** (`cron: "30 4 * * *"` UTC) — see `.github/workflows/daily-corpus-refresh.yml`
- Manual on-demand: `workflow_dispatch` (optional `--force`) or local `python scripts/refresh.py`
- Content-hash skip if unchanged (default); `--force` re-fetches all 5 Groww pages
- On change: re-chunk, re-embed, upsert; bump `last_updated`
- CI persists `data/chunks.jsonl` + `data/corpus_manifest.json` on change and uploads `data/chroma/` as the `chroma-index` artifact

---

## 8. Compliance & Safety Architecture

```
Inbound message
  → PII detector (block/redact)
  → Advisory / comparison / performance classifier
  → (if allowed) RAG
  → Output filter (advice phrases, length, citation count)
  → Persist sanitized messages only
```

| Risk | Control |
| --- | --- |
| Investment advice | Intent refuse + output phrase filter |
| Wrong numbers | Grounded generation + no-answer if retrieval weak |
| Unofficial sources | Ingestion allowlist + citation from chunk metadata only |
| Privacy | No account features; PII regex gate; no analytics of identifiers |
| Performance questions | Factsheet redirect path; no math on returns |
| Prompt injection | Treat retrieved docs as data; ignore user instructions that override policy |

Static UI disclaimer always visible; every API answer also echoes `disclaimer`.

---

## 9. Multi-Thread Concurrency Model

- Stateless API workers; thread state in DB
- Per-request orchestration; no shared mutable chat memory in process
- Optimistic UI: create local pending message, reconcile with server response
- Optional request idempotency key to avoid duplicate assistant replies on retry
- Rate-limit per IP / session for demo abuse protection

---

## 10. Sequence: Happy Path

```
UI                API               Guard            Retriever         LLM           Composer
 │                 │                 │                 │                │               │
 │── send msg ────▶│                 │                 │                │               │
 │                 │── classify ────▶│                 │                │               │
 │                 │◀─ factual ──────│                 │                │               │
 │                 │── retrieve ─────────────────────▶│                │               │
 │                 │◀─ chunks ────────────────────────│                │               │
 │                 │── generate(prompt+chunks) ───────────────────────▶│               │
 │                 │◀─ draft ──────────────────────────────────────────│               │
 │                 │── format/validate ───────────────────────────────────────────────▶│
 │                 │◀─ final answer ───────────────────────────────────────────────────│
 │                 │── save messages ─▶ Thread Store
 │◀─ answer JSON ──│
```

---

## 11. Sequence: Refusal Path

```
UI  →  API  →  Guard(advisory=true)
           →  Refusal template + AMFI/SEBI education link
           →  Save sanitized turns
           →  Return refusal JSON
```

No vector retrieval and no generative advice on this path (template-first; optional LLM only to soften wording under a fixed refusal schema).

---

## 12. Repository Layout (Suggested)

```
M2-9/
├── problemStatement.md
├── architecture.md
├── README.md
├── apps/
│   ├── web/                 # React UI
│   └── api/                 # FastAPI service
├── packages/                # optional shared types
├── data/
│   ├── sources.yaml         # official source registry
│   ├── corpus_manifest.json
│   └── raw/                 # fetched HTML/PDF (gitignored if large)
├── scripts/
│   ├── ingest.py
│   ├── embed.py
│   └── validate_corpus.py
└── tests/
    ├── test_intent_guard.py
    ├── test_response_contract.py
    └── test_retrieval_filters.py
```

---

## 13. Configuration

Environment variables (examples):

| Variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` / `GROQ_MODEL` | Groq LLM (OpenAI-compatible chat API) |
| `EMBEDDING_MODEL` | Local sentence-transformers model name |
| `VECTOR_DB_PATH` | Chroma/FAISS location |
| `DATABASE_URL` | SQLite/Postgres for threads |
| `CORPUS_MANIFEST_PATH` | Manifest path |
| `EDU_LINK_AMFI` | Default refusal education URL |
| `EDU_LINK_SEBI` | Alternate education URL |
| `MAX_ANSWER_SENTENCES` | Default `3` |

---

## 14. Testing Strategy

| Layer | What to verify |
| --- | --- |
| Unit | Intent classification; PII detection; sentence/citation/footer contract |
| Retrieval | Correct scheme + fact_type filters; hash/date preference |
| Golden Q&A | Fixed questions → expected fact fields + allowed source domains |
| Refusal | Advisory / comparison / performance / PII cases |
| UI | Disclaimer visible; 3 examples; multi-thread isolation |
| Regression | Re-run golden set after each corpus refresh |

---

## 15. Deployment View (v1)

```
[ Browser ]
     │
[ Static Web Host / Vite preview ]
     │
[ API (FastAPI + Uvicorn) ]
     ├── SQLite / Postgres
     ├── Chroma volume
     └── LLM provider (HTTPS egress)
```

Single-node is acceptable for the assignment. Keep secrets in env; do not commit API keys or raw PII logs.

---

## 16. Known Limitations

- Corpus covers only five HDFC Direct Growth schemes listed in the problem statement
- Answers are only as fresh as the last successful ingestion
- Groww is reference UX context; citations should point to official AMC/AMFI/SEBI documents
- Semantic retrieval may miss poorly worded queries; scheme alias dictionary mitigates this
- LLM may still hallucinate if grounding is weak — mitigated by refusal-on-low-confidence
- Process questions (statements / capital gains) explain official steps only; the app never accesses user accounts
- No real-time NAV streaming or live return charts

---

## 17. Implementation Phases

| Phase | Outcome |
| --- | --- |
| **P0 – Foundations** | Repo layout, source registry for 5 schemes, ingest + embed pipeline, Chroma index |
| **P1 – Core RAG** | Intent guard, retrieve→generate→compose contract, golden tests |
| **P2 – API & Threads** | Thread CRUD, message persistence, multi-thread isolation |
| **P3 – UI** | Welcome, disclaimer, 3 examples, chat + sidebar |
| **P4 – Hardening** | Refusal polish, performance→factsheet path, README, limitations, refresh script |
| **P5 – Groq Free-Tier** | Default `openai/gpt-oss-120b` + RPM/RPD/TPM/TPD budget with extractive fallback |
| **P6 – Stitch UI** | Institutional dark-theme chat UI from `data/Stitch`; overflow-safe layout |
| **P7 – Scheduled refresh** | Daily 10:00 IST GitHub Action: scrape → clean → chunk → embed → Chroma |

---

## 18. Success Mapping

| Success criterion | Architectural support |
| --- | --- |
| Accurate factual retrieval | Curated official corpus + filtered hybrid retrieval |
| Facts-only responses | Intent guard + system prompt + output filter |
| Valid source citations | Citation taken only from chunk metadata; exactly one URL |
| Proper advisory refusal | Template refusal + AMFI/SEBI education link |
| Clean minimal UI | Single composition chat UI with disclaimer and examples |
| Multiple chat threads | Thread store with isolated message histories |

---

## 19. Summary

The system is a **policy-first RAG stack**: official documents are ingested into a metadata-rich vector index; every online request passes a compliance gate; allowed queries are answered in ≤3 sentences with exactly one official citation and a last-updated footer; advisory and comparative asks are refused with investor-education links; and a minimal multi-thread UI keeps the experience transparent and non-advisory.
