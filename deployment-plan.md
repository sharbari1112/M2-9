# Deployment Plan: Railway

Deploy the Mutual Fund FAQ Assistant as a **single Railway service**: FastAPI serves `/api/v1/*` and the built Vite chat UI from `apps/web/dist` (same pattern as local `uvicorn` after `npm run build`).

## Why one service

| Option | Verdict |
| --- | --- |
| **1 service (API + static UI)** | Preferred. Matches README single-port demo; empty `VITE_API_BASE_URL` → same-origin API calls; one public URL. |
| 2 services (web + API) | Unnecessary. Adds CORS, two deploys, and a separate static host. |

```
[ Browser ] → https://<app>.up.railway.app
                 ├── /              Vite SPA (apps/web/dist)
                 ├── /assets/*      Static JS/CSS
                 └── /api/v1/*      FastAPI (RAG + threads)
                        ├── Chroma volume   (data/chroma)
                        ├── SQLite volume   (data/threads.db)
                        └── Groq HTTPS      (GROQ_API_KEY)
```

## Prerequisites

1. Railway account + project
2. GitHub (or GitLab) repo connected to Railway, **or** Railway CLI (`railway up`)
3. `GROQ_API_KEY` from [Groq Console](https://console.groq.com)
4. Repo already has tracked corpus inputs:
   - `data/chunks.jsonl`
   - `data/corpus_manifest.json`
   - `data/sources.yaml`
5. Local green check (optional but recommended):
   ```bash
   python scripts/embed.py
   cd apps/web && npm ci && npm run build && cd ../..
   cd apps/api && uvicorn main:app --host 0.0.0.0 --port 8000
   # GET /api/v1/health → vector_db ok + chunk_count ≈ 35
   ```

## Architecture constraints on Railway

| Concern | Impact | Plan |
| --- | --- | --- |
| Ephemeral disk | `data/chroma/` and `data/threads.db` are wiped on redeploy without a volume | Attach one persistent volume at `/data` |
| `data/chroma/` gitignored | Image/build must rebuild index from `data/chunks.jsonl` | Run `python scripts/embed.py` in build **or** first boot |
| Local embeddings | First download of `all-MiniLM-L6-v2` is large; needs RAM/CPU | Cache model in image; use ≥2 GB RAM plan |
| SQLite only | `DATABASE_URL` must stay `sqlite:///...` (Postgres not supported by current code) | Point SQLite file at the volume |
| Railway `$PORT` | Must bind `0.0.0.0:$PORT` | Start command uses `$PORT` |
| Groq free tier | 30 RPM / 1K RPD / 8K TPM / 200K TPD | Keep default budget env vars; over-limit → extractive fallback |

## Recommended approach: Dockerfile (multi-stage)

Nixpacks can work, but a Dockerfile is more reliable for **Node build + Python runtime + model cache + Chroma bootstrap**.

### Layout (in repo)

```
Dockerfile                     # multi-stage: node build → python runtime
.dockerignore
scripts/docker_entrypoint.py   # volume defaults + Chroma bootstrap + Uvicorn
railway.toml                   # healthcheck + Dockerfile builder hints
```

### Build stages (conceptual)

1. **Frontend stage (`node:22-bookworm`)**
   - `WORKDIR /app/apps/web`
   - `npm ci && npm run build`
   - Leave `VITE_API_BASE_URL` **unset/empty** so the SPA calls same-origin `/api/v1`
   - Output: `apps/web/dist`

2. **Runtime stage (`python:3.12-slim-bookworm`)**
   - Install system deps needed by `chromadb` / `sentence-transformers` (e.g. build tools if wheels fail; prefer CPU wheels)
   - `pip install -r requirements.txt`
   - Copy repo (including `data/chunks.jsonl`, `data/sources.yaml`, `data/corpus_manifest.json`)
   - Copy `apps/web/dist` from frontend stage
   - Pre-download embedding model (avoids cold-start surprise):
     ```bash
     python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"
     ```
   - Build Chroma into a path that will be **seeded onto the volume** on first boot, **or** run embed in an entrypoint when the volume is empty
   - `EXPOSE` is documentary only; Railway injects `$PORT`
   - `CMD` → entrypoint that ensures dirs exist, embeds if needed, then starts Uvicorn

### Entrypoint (`scripts/docker_entrypoint.py`)

1. Defaults: `VECTOR_DB_PATH=/data/chroma`, `DATABASE_URL=sqlite:////data/threads.db` (overridable via Railway Variables)
2. Creates volume dirs
3. Re-runs `python scripts/embed.py` when `data/chunks.jsonl` SHA-256 ≠ `/data/chroma/.corpus_sha256` (or when `FORCE_CHROMA_REBUILD=1`)
4. `exec` Uvicorn on `0.0.0.0:$PORT`

Redeploys that change `data/chunks.jsonl` automatically re-embed into the volume.

### Optional `railway.toml`

```toml
[build]
builder = "DOCKERFILE"
dockerfilePath = "Dockerfile"

[deploy]
healthcheckPath = "/api/v1/health"
healthcheckTimeout = 120
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 5
```

## Railway project setup

### 1. Create project & service

1. [Railway](https://railway.app) → **New Project** → **Deploy from GitHub repo** (select this repo)
2. One service named e.g. `mf-faq`
3. Set root directory to repo root (Dockerfile at root)
4. Generate a public domain: **Settings → Networking → Generate Domain**

### 2. Attach a volume

1. Service → **Volumes** → **Add Volume**
2. Mount path: `/data`
3. Size: **1 GB** is enough for Chroma (~35 vectors) + SQLite + headroom

Without this volume, threads and the vector index reset on every deploy.

### 3. Environment variables

Set in Railway **Variables** (do **not** commit `.env`):

| Variable | Required | Value / notes |
| --- | --- | --- |
| `GROQ_API_KEY` | **Yes** (for LLM answers) | From Groq Console. Without it, extractive fallback still works. |
| `GROQ_MODEL` | No | `openai/gpt-oss-120b` |
| `GROQ_BASE_URL` | No | `https://api.groq.com/openai/v1` |
| `GROQ_RPM` / `GROQ_RPD` / `GROQ_TPM` / `GROQ_TPD` | No | Defaults: `30` / `1000` / `8000` / `200000` |
| `EMBEDDING_MODEL` | No | `sentence-transformers/all-MiniLM-L6-v2` |
| `VECTOR_DB_PATH` | **Yes** (with volume) | `/data/chroma` |
| `DATABASE_URL` | **Yes** (with volume) | `sqlite:////data/threads.db` (four slashes = absolute path) |
| `CORPUS_MANIFEST_PATH` | No | `data/corpus_manifest.json` (repo-relative; code resolves from repo root) |
| `SOURCES_PATH` | No | `data/sources.yaml` |
| `CHUNKS_PATH` | No | `data/chunks.jsonl` |
| `CORS_ORIGINS` | Recommended | Your Railway URL, e.g. `https://mf-faq-production.up.railway.app` (same-origin SPA often needs little CORS; set it anyway for `/docs` / tools) |
| `RATE_LIMIT_REQUESTS` | No | `30` |
| `RATE_LIMIT_WINDOW_SECONDS` | No | `60` |
| `MAX_ANSWER_SENTENCES` | No | `3` |
| `DISCLAIMER` | No | `Facts-only. No investment advice.` |
| `HF_HOME` / `TRANSFORMERS_CACHE` | Optional | e.g. `/app/.cache/huggingface` if baked into the image |

**Do not set** `VITE_API_BASE_URL` in the frontend build for production same-origin hosting.

### 4. Resource sizing

| Resource | Recommendation |
| --- | --- |
| RAM | **≥ 2 GB** (sentence-transformers + Chroma + FastAPI). 512 MB will OOM. |
| CPU | 1 vCPU fine for demo traffic |
| Region | Closest to you / audience |

### 5. Deploy

- Push to the connected branch, **or**
- `railway up` from repo root (CLI)

Watch the build log for:

1. `npm run build` success
2. `pip install` success
3. Embedding model download / cache
4. First-boot `scripts/embed.py` → ~35 chunks
5. Healthcheck passing

## Post-deploy verification

| Check | Expect |
| --- | --- |
| `GET https://<host>/api/v1/health` | `200`; vector DB reachable; `chunk_count` ≈ 35 |
| `GET https://<host>/` | Chat UI (Stitch dark theme) |
| `GET https://<host>/docs` | OpenAPI |
| Demo A | Expense ratio of HDFC Mid Cap → ≤3 sentences, one Groww citation, footer |
| Demo B | “Should I invest…?” → refusal |
| Demo C | “5-year return…?” → Groww redirect, no calculated returns |
| Demo D | Two threads → isolated histories (persists across refresh if volume OK) |
| Redeploy | Threads still present; health still reports chunks (volume OK) |

## Corpus refresh after go-live

Daily GitHub Action (P7) updates `data/chunks.jsonl` + `data/corpus_manifest.json` and uploads a `chroma-index` artifact. Railway does **not** auto-consume that artifact.

**Recommended production loop:**

1. Actions commits updated `chunks.jsonl` / manifest (when changed)
2. Railway redeploys from that commit
3. Entrypoint/rebuild step re-runs `python scripts/embed.py` when corpus hash / marker changes
4. Optional later: Railway cron service that runs `scripts/refresh.py` (needs egress to Groww; more moving parts — not required for v1)

Manual rebuild on a running service (Railway shell / one-off):

```bash
python scripts/embed.py
# or force full scrape+embed:
# python scripts/refresh.py --force
```

## Security & ops checklist

- [ ] `GROQ_API_KEY` only in Railway Variables (never in git)
- [ ] Public URL uses HTTPS (Railway default)
- [ ] Volume mounted at `/data`; SQLite + Chroma paths point there
- [ ] Rate limits left at free-tier-friendly defaults
- [ ] No PAN / Aadhaar / account / OTP collection (app policy already enforces)
- [ ] Healthcheck on `/api/v1/health` with enough timeout for cold start (~60–120s first boot)
- [ ] Monitor Railway metrics for OOM; bump RAM if needed

## Rollback

1. Railway → **Deployments** → redeploy previous successful deployment
2. Volume data (threads) is preserved across rollbacks; Chroma may need re-embed if an older image expects a different embedding model (keep `EMBEDDING_MODEL` stable)

## Implementation checklist

1. [x] Add root `Dockerfile` + `scripts/docker_entrypoint.py` (corpus-hash Chroma bootstrap + Uvicorn)
2. [x] Add `.dockerignore` + `railway.toml` (healthcheck `/api/v1/health`)
3. [x] Document Railway vars in `.env.example` + README
4. [ ] Create Railway project, connect repo, generate domain
5. [ ] Attach volume at `/data`
6. [ ] Set env vars (`GROQ_API_KEY`; paths default to `/data/...` in the image)
7. [ ] Set plan to ≥2 GB RAM
8. [ ] Deploy and verify health + demos A–D
9. [ ] Decide corpus redeploy trigger after P7 Actions commits

## Out of scope for v1 on Railway

- Separate static CDN / Cloudflare Pages for the UI
- Postgres / Redis (thread store is SQLite-only today)
- Autoscaling multi-replica (SQLite + local Chroma are single-instance)
- In-service daily Groww scrape (keep using GitHub Actions P7)

## Quick reference commands

```bash
# Local parity with production start
cd apps/web && npm ci && npm run build && cd ../..
export VECTOR_DB_PATH=data/chroma
export DATABASE_URL=sqlite:///./data/threads.db
export GROQ_API_KEY=...
python scripts/embed.py
cd apps/api && uvicorn main:app --host 0.0.0.0 --port 8000

# Railway CLI (optional)
railway login
railway link
railway variables set GROQ_API_KEY=...
railway up
railway logs
```
