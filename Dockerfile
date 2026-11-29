# syntax=docker/dockerfile:1.7
# MandiVoice app image: compiled React SPA + FastAPI + voice + agent + SQLite.
# Models are NOT baked in. They download (pinned, checksum verified) into the /models volume on first start.

FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build

FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS py
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
RUN useradd --uid 10001 --create-home mandi && mkdir -p /data /models && chown mandi /data /models
COPY --from=py /opt/venv /opt/venv
WORKDIR /app
COPY backend/app ./app
COPY models.lock.json ./models.lock.json
COPY data/snapshots ./snapshots
COPY --from=web /web/dist /srv/static
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data MODELS_DIR=/models STATIC_DIR=/srv/static SNAPSHOT_DIR=/app/snapshots \
    MODELS_LOCK=/app/models.lock.json LLM_BASE_URL=http://llm:8080
USER mandi
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"
CMD ["uvicorn", "app.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
