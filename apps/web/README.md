# HDFC Scheme Facts — Web UI (P3 / P6)

React + Vite chat UI for the Mutual Fund FAQ Assistant.

**P6** applies the institutional dark theme from [`data/Stitch`](../../data/Stitch) (Newsreader + Plus Jakarta Sans, maritime charcoal / teal), with overflow-safe layout (`max-width: 840px` reading column, wrapping citations, horizontal chip scroll).

## Setup

```bash
# from repo root (requires Node 18+)
cd apps/web
copy .env.example .env
npm install
npm run dev
```

Open http://localhost:5173 — API must be running on http://127.0.0.1:8000 (`uvicorn` from `apps/api`).

| Env | Purpose |
| --- | --- |
| `VITE_API_BASE_URL` | FastAPI origin (default `http://127.0.0.1:8000`). Leave empty to use the Vite `/api` proxy. |

## Features

1. Vite + React app with API client for threads / messages / meta
2. Welcome message, three example questions, persistent disclaimer pill
3. Chat with Stitch chrome: answer card, refusal (compliance) block, performance redirect CTA, citation + footer
4. Thread sidebar: new inquiry, switch, rename, delete; offline/error toast
5. Responsive layout (desktop rail + mobile drawer); no login or PII capture fields
