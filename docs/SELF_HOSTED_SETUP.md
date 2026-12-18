# Self-Hosted Local Setup (5-Minute Guide)

Run MandiVoice locally using **Docker Compose** — no Google Cloud account, CLI, service-account key, credit card, or manual database setup required.

---

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine + Compose v2/v5)
- `git`
- *(Optional)* A Google AI Studio API key if you want live voice / Gemini BYOK mode (see [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md))

---

## Quick Start (Offline Demo — Default)

```bash
git clone https://github.com/mahesh-mettireddy/mandivoice.git
cd mandivoice
cp .env.example .env

# Generate a strong local PostgreSQL password (required)
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 16)|" .env

# Optional: enable the 3 synthetic demo accounts with your own local password (min 12 chars)
# sed -i "s|^SEED_DEMO_DATA=.*|SEED_DEMO_DATA=true|" .env
# sed -i "s|^SEED_DEMO_PASSWORD=.*|SEED_DEMO_PASSWORD=<choose-a-12+-char-password>|" .env

docker compose up --build -d
```

Open **http://localhost:8080** (or `http://localhost:$APP_PORT` if you changed `APP_PORT`).

> **Note:** Docker Compose prints a harmless warning (`Found multiple config files with supported names: compose.yaml, docker-compose.yml`). Compose automatically uses **`compose.yaml`**, while `docker-compose.yml` is preserved as archived hackathon configuration.

### What starts automatically

1. **`db`** (`postgres:16-alpine`) — PostgreSQL 16 with persistent volume `mandivoice_pgdata` (not exposed on a public host port).
2. **`migrate`** — Runs idempotent Alembic migrations (`001` → `008`), imports the bundled historical Agmarknet market snapshot (`5,700` observations dated `2026-11-29`, SHA-256 verified), and (only when `SEED_DEMO_DATA=true`, `APP_ENV=local`, and `SEED_DEMO_PASSWORD` is at least 12 characters) creates clearly labeled synthetic demo accounts.
3. **`app`** — FastAPI serving the built React/Vite UI and API on `127.0.0.1:8080` as non-root user `10001:10001` (reuses the single `mandivoice-local:latest` image built for `migrate`).

Check status:

```bash
docker compose ps
curl http://localhost:8080/api/v1/health/live
```

---

## Optional Synthetic Demo Accounts (Local-Only Fixtures)

Demo seeding is **disabled by default** (`SEED_DEMO_DATA=false`). To enable the pre-built 500 kg Tomato showcase locally, set `SEED_DEMO_DATA=true` and choose your own `SEED_DEMO_PASSWORD` (minimum 12 characters) in `.env` before starting `migrate`. If `SEED_DEMO_PASSWORD` is omitted or shorter than 12 characters, seeding is skipped cleanly with no error.

Demo seeding is strictly refused outside `APP_ENV=local` or whenever `K_SERVICE` or `PUBLIC_BASE_URL` is set.

| Username | Role | Password | Pre-seeded scenario |
|---|---|---|---|
| `demo_farmer_1` | Farmer (`SELLER`) | Your local `SEED_DEMO_PASSWORD` | Published `300 kg` Tomato @ `₹24/kg` (divisible, buyer pickup) |
| `demo_farmer_2` | Farmer (`SELLER`) | Your local `SEED_DEMO_PASSWORD` | Published `200 kg` Tomato @ `₹26/kg` (divisible, buyer pickup) |
| `demo_buyer_1` | Buyer (`BUYER`) | Your local `SEED_DEMO_PASSWORD` | Active `500 kg` Tomato goal capped at `₹13,000` (allocates `₹12,400`, `₹600` unused) |

You can also register brand-new Farmer or Buyer accounts from the UI at any time (try any synthetic PIN such as `500001` / Hyderabad GPO).

---

## Lightweight Non-Docker Installation (Low Disk Space)

If you prefer not to install Docker or have limited disk space (Docker images + build cache take ~3 GB total), run MandiVoice directly with **Python 3.11 + `uv`**, **Node.js 22**, and a **local PostgreSQL 16** database:

```bash
# 1. Install pinned backend & frontend dependencies
uv sync --project backend --frozen --python 3.11 --group dev
npm --prefix frontend ci
npm --prefix frontend run build

# 2. Configure your local PostgreSQL 16 database URL (substitute your own local credentials)
export APP_ENV=local
export COOKIE_SECURE=0
export AI_PROVIDER=offline
export ALLOW_PAID_PROVIDERS=false
export MARKET_LIVE=false
export DATABASE_URL="postgresql+psycopg://<db_user>:<db_password>@127.0.0.1:5432/mandivoice"
export PYTHONPATH=backend

# 3. Run migrations, import the bundled 5,700-row snapshot, and optionally seed demo accounts
backend/.venv/bin/alembic -c alembic.ini upgrade head
backend/.venv/bin/python -m adapters.farmer_data

# Optional synthetic demo accounts (set your own 12+ char password):
# SEED_DEMO_DATA=true SEED_DEMO_PASSWORD="<choose-a-12+-char-password>" backend/.venv/bin/python -m adapters.demo_seed

# 4. Serve API + built UI on http://127.0.0.1:8010
backend/.venv/bin/python -m bootstrap.serve --host 127.0.0.1 --port 8010
```

> **Windows PowerShell:** Use `backend\.venv\Scripts\python.exe` and `backend\.venv\Scripts\alembic.exe`, and set variables via `$env:KEY = "value"`. Add `--extra voice` to `uv sync` only if you intend to use `AI_PROVIDER=gemini` with Google GenAI / live audio.

---

## Switching to Gemini BYOK (Interactive Voice & Tool Calling)

1. Edit `.env`:
   ```env
   AI_PROVIDER=gemini
   GEMINI_API_KEY=<your-google-ai-studio-key>
   GEMINI_TEXT_MODEL=gemini-2.5-flash-lite
   GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025
   ```
2. Recreate the `app` container:
   ```bash
   docker compose up -d app
   ```
3. Click **Talk live with Wishu** for bidirectional native voice (English, Hindi, Telugu) or type directly in the Wishu bar.

See [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md) for Ollama mode (optional, zero automatic model downloads), error codes, and quota safeguards.

---

## Configuration Reference

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `local` | Must be `local` for HTTP loopback cookies and demo seeding |
| `APP_PORT` | `8080` | Host loopback port (`127.0.0.1:$APP_PORT`) |
| `COOKIE_SECURE` | `0` | HTTP loopback only when `APP_ENV=local` and `MV_DOCKER_LOCAL=1`; use `1` behind HTTPS |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | `mandivoice` / `mandivoice` / *(required, empty placeholder)* | Local Compose database credentials (generate locally, e.g. `openssl rand -hex 16`) |
| `SEED_DEMO_DATA` | `false` | Opt-in idempotent seeding of the 3 synthetic demo accounts (local only) |
| `SEED_DEMO_PASSWORD` | *(empty)* | Required (min 12 chars) when `SEED_DEMO_DATA=true`; skipped cleanly otherwise |
| `AI_PROVIDER` | `offline` | `offline` \| `gemini` \| `ollama` \| `vertex` (legacy) |
| `ALLOW_PAID_PROVIDERS` | `false` | Blocks managed Vertex AI unless explicitly `true` |
| `GEMINI_API_KEY` | *(empty)* | Google AI Studio key (BYOK) |
| `GEMINI_TEXT_MODEL` | `gemini-2.5-flash-lite` | Text/tool-calling model for `/api/v1/wishu/turn` |
| `GEMINI_LIVE_MODEL` | `gemini-2.5-flash-native-audio-preview-12-2025` | Live native-audio model for `/api/v1/wishu/live` |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Local Ollama endpoint (text mode, no automatic model downloads) |
| `OLLAMA_MODEL` | *(empty)* | Pre-pulled Ollama model name (e.g., `qwen2.5:7b`) |
| `VOICE_SESSION_MAX_MINUTES` | `10` | Max duration per Live WebSocket session (`1..30`) |
| `MAX_AI_REQUESTS_PER_MINUTE` | `30` | Per-user sliding-window AI cap (`1..120`) |
| `MAX_OUTPUT_TOKENS` | `1024` | Max tokens per model generation (`128..4096`) |
| `HISTORY_RETENTION_DAYS` | `30` | Retention window for `turns` and `conversation_memory` |
| `MARKET_LIVE` | `false` | Optional live Agmarknet refresh (`true`/`1` requires `AGMARKNET_API_KEY`) |
| `AGMARKNET_API_KEY` | *(empty)* | Optional `data.gov.in` API key |

---

## Troubleshooting

- **Port `8080` already in use:** Set `APP_PORT=8090` in `.env` and run `docker compose up -d app`.
- **Login cookie not sticking:** Access via `http://localhost:8080` or `http://127.0.0.1:8080` (not `0.0.0.0` or a LAN IP), matching `APP_ENV=local`, `COOKIE_SECURE=0`, `MV_DOCKER_LOCAL=1`.
- **Microphone blocked in browser:** Use `http://localhost:8080` (browsers treat `localhost` as a secure context for `getUserMedia`). Use **Type instead** anytime.
- **Compose fails on missing `POSTGRES_PASSWORD`:** Set `POSTGRES_PASSWORD` in `.env` (generate with `openssl rand -hex 16`).
- **`INVALID_KEY` / `QUOTA_EXHAUSTED` / `MODEL_UNAVAILABLE`:** Verify `GEMINI_API_KEY` and model names in `.env`, or set `AI_PROVIDER=offline` and run `docker compose up -d app`.
- **Inspect logs:** `docker compose logs -f app` or `docker compose logs migrate`.

---

## Stopping & Cleaning Up

```bash
# Stop containers (preserves database volume)
docker compose down

# Stop containers AND delete local PostgreSQL data volume
docker compose down -v

# Remove locally built image and reclaim build cache (optional)
docker image rm mandivoice-local:latest postgres:16-alpine
docker builder prune
```

---

## Archived Cloud Deployment Files

`docker-compose.yml`, `compose.google.yaml`, `compose.evidence.yaml`, `compose.market.yaml`, and `docs/CLOUD_DECOMMISSION_REPORT.md` are retained solely as historical documentation of the Scaler × Wispr Flow hackathon deployment. Use `compose.yaml` for all self-hosted runs.
