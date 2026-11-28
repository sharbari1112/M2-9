# Mutual Fund FAQ Assistant — Railway / container image
# Stage 1: Vite SPA (same-origin API; leave VITE_API_BASE_URL empty)
# Stage 2: FastAPI + Chroma + local embeddings

FROM node:22-bookworm-slim AS web

WORKDIR /app/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
# Empty → browser calls /api/v1 on the same host as the SPA
ENV VITE_API_BASE_URL=
RUN npm run build


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface \
    TRANSFORMERS_CACHE=/app/.cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/app/.cache/sentence-transformers \
    VECTOR_DB_PATH=/data/chroma \
    DATABASE_URL=sqlite:////data/threads.db

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
# CPU torch first so sentence-transformers does not pull a CUDA wheel
RUN pip install --upgrade pip \
    && pip install torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements.txt

COPY apps/api ./apps/api
COPY scripts ./scripts
COPY data/chunks.jsonl data/corpus_manifest.json data/sources.yaml ./data/
RUN mkdir -p data/raw data/chroma /data/chroma \
    && chmod +x scripts/docker_entrypoint.py

COPY --from=web /app/apps/web/dist ./apps/web/dist

# Bake embedding weights into the image (avoids download on every cold start)
RUN python -c "from sentence_transformers import SentenceTransformer; \
    SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

EXPOSE 8000

# Railway injects PORT; entrypoint bootstraps Chroma then starts Uvicorn
ENTRYPOINT ["python", "scripts/docker_entrypoint.py"]
