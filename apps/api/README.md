# API (`apps/api`)

FastAPI service for the Mutual Fund FAQ assistant. Shared Python package: `mf_faq`.

## Run (P2)

From the repo root (with `.venv` active and deps installed):

```bash
# ensure PYTHONPATH includes apps/api, or run from apps/api:
cd apps/api
uvicorn main:app --reload --port 8000
```

OpenAPI docs: http://127.0.0.1:8000/docs

### Base path

`/api/v1`

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Liveness + Chroma reachability (`vector_db`, `chunk_count`) |
| `GET` | `/threads` | List threads |
| `POST` | `/threads` | Create thread |
| `PATCH` | `/threads/{id}` | Rename thread |
| `DELETE` | `/threads/{id}` | Delete thread + messages |
| `GET` | `/threads/{id}/messages` | Message history |
| `POST` | `/threads/{id}/messages` | Chat turn (optional `Idempotency-Key` header) |
| `GET` | `/meta/schemes` | Supported schemes + example questions |
| `GET` | `/meta/disclaimer` | `Facts-only. No investment advice.` |

Threads persist in SQLite (`DATABASE_URL`, default `data/threads.db`).

### LLM (P5)

Default model: `openai/gpt-oss-120b` via Groq. Client-side budget matches free-tier caps (30 RPM, 1K RPD, 8K TPM, 200K TPD). Over-limit or HTTP 429 → extractive fallback from retrieved chunks.
