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
docker compose up --build -d
```

Open **http://localhost:8080** (or `http://localhost:$APP_PORT` if you changed `APP_PORT`).

### What starts automatically

1. **`db`** (`postgres:16-bookworm`) — PostgreSQL 16 with persistent volume `mandivoice_pgdata` (not exposed on a public host port).
2. **`migrate`** — Runs idempotent Alembic migrations (`001` → `008`), imports the bundled historical Agmarknet market snapshot (`5,700` observations dated `2026-11-29`, SHA-256 verified), and (when `SEED_DEMO_DATA=true` and `APP_ENV=local`) creates clearly labeled synthetic demo accounts.
3. **`app`** — FastAPI serving the built React/Vite UI and API on `127.0.0.1:8080` as non-root user `10001:10001`.

Check status:

```bash
docker compose ps
curl http://localhost:8080/api/v1/health/live
```

---

## Pre-Seeded Demo Accounts (Local-Only Synthetic Fixtures)

When `SEED_DEMO_DATA=true` (default in `.env.example`, strictly disabled outside `APP_ENV=local`):

| Username | Role | Password *(local demo only)* | Pre-seeded scenario |
|---|---|---|---|
| `demo_farmer_1` | Farmer (`SELLER`) | `MandiDemo#2026` | Published `300 kg` Tomato @ `₹24/kg` (divisible, buyer pickup) |
| `demo_farmer_2` | Farmer (`SELLER`) | `MandiDemo#2026` | Published `200 kg` Tomato @ `₹26/kg` (divisible, buyer pickup) |
| `demo_buyer_1` | Buyer (`BUYER`) | `MandiDemo#2026` | Active `500 kg` Tomato goal capped at `₹13,000` (allocates `₹12,400`, `₹600` unused) |

You can also register brand-new Farmer or Buyer accounts from the UI at any time (try any synthetic PIN such as `500001` / Hyderabad GPO).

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

See [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md) for Ollama mode, error codes, and quota safeguards.

---

## Configuration Reference

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `local` | Must be `local` for HTTP loopback cookies and demo seeding |
| `APP_PORT` | `8080` | Host loopback port (`127.0.0.1:$APP_PORT`) |
| `COOKIE_SECURE` | `0` | HTTP loopback only when `APP_ENV=local` and `MV_DOCKER_LOCAL=1`; use `1` behind HTTPS |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | `mandivoice` / `mandivoice` / `mandivoice_local_dev` | Local Compose database credentials (change before any non-local exposure) |
| `SEED_DEMO_DATA` | `true` | Seeds the 3 synthetic demo accounts idempotently (local only) |
| `AI_PROVIDER` | `offline` | `offline` \| `gemini` \| `ollama` \| `vertex` (legacy) |
| `ALLOW_PAID_PROVIDERS` | `false` | Blocks managed Vertex AI unless explicitly `true` |
| `GEMINI_API_KEY` | *(empty)* | Google AI Studio key (BYOK) |
| `GEMINI_TEXT_MODEL` | `gemini-2.5-flash-lite` | Text/tool-calling model for `/api/v1/wishu/turn` |
| `GEMINI_LIVE_MODEL` | `gemini-2.5-flash-native-audio-preview-12-2025` | Live native-audio model for `/api/v1/wishu/live` |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Local Ollama endpoint (text mode) |
| `OLLAMA_MODEL` | *(empty)* | Installed Ollama model name (e.g., `qwen2.5:7b`) |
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
- **`INVALID_KEY` / `QUOTA_EXHAUSTED` / `MODEL_UNAVAILABLE`:** Verify `GEMINI_API_KEY` and model names in `.env`, or set `AI_PROVIDER=offline` and run `docker compose up -d app`.
- **Inspect logs:** `docker compose logs -f app` or `docker compose logs migrate`.

---

## Stopping & Cleaning Up

```bash
# Stop containers (preserves database volume)
docker compose down

# Stop containers AND delete local PostgreSQL data volume
docker compose down -v

# Remove locally built image (optional)
docker image rm mandivoice-app mandivoice-migrate
```

---

## Archived Cloud Deployment Files

`docker-compose.yml`, `compose.google.yaml`, `compose.evidence.yaml`, `compose.market.yaml`, and `docs/CLOUD_DECOMMISSION_REPORT.md` are retained solely as historical documentation of the Scaler × Wispr Flow hackathon deployment. Use `compose.yaml` for all self-hosted runs.
