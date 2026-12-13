FROM node:22-bookworm-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=secret,id=mv_cloud_ca,required=false if [ -f /run/secrets/mv_cloud_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/mv_cloud_ca; fi; npm ci --no-audit --no-fund
COPY frontend ./
COPY backend/authorization/review_text.json /src/backend/authorization/review_text.json
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.9 AS uv
FROM python:3.11-slim-bookworm AS server
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv
ENV PATH="/srv/backend/.venv/bin:$PATH" PYTHONPATH=/srv/backend PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STATIC_DIR=/srv/frontend/dist
COPY backend/pyproject.toml backend/uv.lock /srv/backend/
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN --mount=type=secret,id=mv_cloud_ca,required=false if [ -f /run/secrets/mv_cloud_ca ]; then export SSL_CERT_FILE=/run/secrets/mv_cloud_ca; fi; uv sync --system-certs --directory /srv/backend --frozen --extra voice --no-dev --no-install-project
COPY backend backend
COPY migrations migrations
COPY alembic.ini .
COPY data/snapshots data/snapshots
COPY --from=web /src/frontend/dist frontend/dist
# Cloud checkouts may store source files and directories owner-only.
RUN chmod -R a+rX /srv/backend /srv/migrations /srv/data /srv/frontend /srv/alembic.ini
USER 10001:10001
RUN python -c 'from google.auth.transport.requests import Request' && ffprobe -version && ffmpeg -version
EXPOSE 8010
CMD ["python","-m","bootstrap.serve","--host","0.0.0.0"]
