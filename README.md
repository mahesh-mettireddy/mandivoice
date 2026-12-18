<h1 align="center">MandiVoice</h1>

<p align="center"><b>Your produce. Your price. Your voice.</b><br>
A voice-first agricultural commerce workspace for Indian farmers and buyers.<br>Speak naturally. Plan intelligently. Approve every agreement.</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence: Apache-2.0" src="https://img.shields.io/badge/licence-Apache--2.0-1E7A4C"></a>
  <img alt="Self-Hosted Docker" src="https://img.shields.io/badge/deploy-Docker%20Compose%20(local--first)-2E4A7D">
  <img alt="PostgreSQL 16" src="https://img.shields.io/badge/database-PostgreSQL%2016-2E4A7D">
  <img alt="UI: English, Hindi, Telugu" src="https://img.shields.io/badge/UI-en%20%7C%20hi%20%7C%20te-F2A900">
  <img alt="Release: v1.1.1-self-hosted" src="https://img.shields.io/badge/release-v1.1.1--self--hosted-1E7A4C">
</p>

<p align="center">
  <a href="#problem--solution">Problem</a> ·
  <a href="#5-minute-local-setup">Quick start</a> ·
  <a href="#operating-modes">AI modes</a> ·
  <a href="#product-tour">Product tour</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#test-results">Tests</a> ·
  <a href="#hackathon-archive--cloud-shutdown">Hackathon archive</a>
</p>

> **Hackathon closure notice:** MandiVoice was built for the **Scaler × Wispr Flow Hackathon**. The original Google Cloud Run deployment has been **decommissioned** (`billingEnabled: false`, project `mandivoice` scheduled for deletion at `2026-12-18T19:55:27Z`) and preserved at Git tag [`v1.0.0-hackathon`](https://github.com/mahesh-mettireddy/mandivoice/releases/tag/v1.0.0-hackathon). This repository is now a **portable, local-first, Docker Compose application** requiring **no cloud account or API key** to run. See [docs/CLOUD_DECOMMISSION_REPORT.md](docs/CLOUD_DECOMMISSION_REPORT.md).

<p align="center"><img src="docs/img/v1/ui/09-procurement-allocation-desk.png" alt="Actual MandiVoice buyer workspace: constrained multi-supplier procurement allocation plan with explicit shortfall and unused budget" width="820"></p>
<p align="center"><sub>Actual browser capture from the V1 workspace: a constrained multi-supplier procurement plan with an explicit supply shortfall and unused budget. Demo accounts only.</sub></p>

---

## Problem & Solution

Smallholder farmers and regional produce buyers still coordinate wholesale trades across scattered phone calls, mental math, and untracked verbal updates. MandiVoice turns natural speech (or text) in **English, Hindi, and Telugu** into validated, auditable commercial workflows—while keeping **100% of binding commercial authority with the human user**.

- **Farmers (Sellers):** Check dated historical Agmarknet mandi price references, draft produce lots incrementally, respond to offers/counteroffers, track public buyer demand, and monitor earnings.
- **Buyers:** Set private capped-budget procurement goals (never exposed to sellers), compute exact multi-supplier allocation plans in whole kg and integer paise, preview supplier exclusions, request private quotes, and track committed orders.
- **Wishu (Voice & Text Assistant):** Direct multi-tool function calling backed by **PostgreSQL persistent conversation memory** (`conversation_memory`, `conversations.memory_summary`, `conversations.memory_state`) so crop context, user preferences, and active drafts survive turn switches, interruptions, and reloads.
- **Human-Only Commit:** No AI model can publish a listing, submit/counter an offer, approve a proposal, or create an agreement. Every consequential action opens an immutable `ReviewCard` requiring explicit bilateral approval on identical terms before stock decrements atomically.

### Signature 500 kg Procurement Showcase (Optional Local Seed)

Demo seeding is disabled by default (`SEED_DEMO_DATA=false`). When enabled locally (`SEED_DEMO_DATA=true` and your own `SEED_DEMO_PASSWORD`, min 12 chars), MandiVoice seeds three synthetic accounts (`demo_farmer_1`, `demo_farmer_2`, `demo_buyer_1`):
- `demo_farmer_1` — `300 kg` Tomato @ `₹24/kg` (`₹7,200`)
- `demo_farmer_2` — `200 kg` Tomato @ `₹26/kg` (`₹5,200`)
- `demo_buyer_1` — `500 kg` Tomato goal capped at `₹13,000` → allocates **`₹12,400` total, `₹600` unused budget, `0 kg` shortfall**.

---

## 5-Minute Local Setup

```bash
git clone https://github.com/mahesh-mettireddy/mandivoice.git
cd mandivoice
cp .env.example .env
# Set a local database password (required)
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 16)|" .env
docker compose up --build -d
```

Open **http://localhost:8080** (no GCP account, CLI, service account, credit card, or manual DB setup required).

> **Low disk space / no Docker?** See the [lightweight non-Docker setup](docs/SELF_HOSTED_SETUP.md#lightweight-non-docker-installation-low-disk-space) using Python 3.11 + `uv`, Node.js 22, and local PostgreSQL 16.

Verify health:

```bash
docker compose ps
curl http://localhost:8080/api/v1/health/live
```

Stop and clean up:

```bash
# Stop containers (keeps database volume)
docker compose down

# Stop containers AND delete local database volume
docker compose down -v
```

For full troubleshooting and environment variable documentation, see [docs/SELF_HOSTED_SETUP.md](docs/SELF_HOSTED_SETUP.md).

---

## Operating Modes

| Mode (`AI_PROVIDER`) | Credentials | External Calls | Voice | Behavior |
|---|---|---|---|---|
| **`offline`** *(default)* | None | **Zero** | Text | Deterministic Wishu tool execution + bundled 5,700-row Agmarknet snapshot (`2026-11-29`). UI clearly displays **`Offline demo · simulated, no external AI`**. |
| **`gemini`** *(BYOK)* | Your own `GEMINI_API_KEY` | Google AI Studio Developer API | Native Gemini Live 24 kHz audio (EN/HI/TE) + text | Direct multi-turn tool calling via `gemini-2.5-flash-lite` and bidirectional native voice via `gemini-2.5-flash-native-audio-preview-12-2025`. Zero Vertex AI or GCP project required. |
| **`ollama`** *(optional)* | None | Local Ollama only | Text only | Optional local LLM using the exact same tool registry and PostgreSQL memory (no automatic model downloads; no multilingual Live speech claim). |

`ALLOW_PAID_PROVIDERS=false` is enforced by default — there is **never** a silent fallback to any paid provider. See [docs/AI_PROVIDER_CONFIGURATION.md](docs/AI_PROVIDER_CONFIGURATION.md) for setup, free-tier notes, API key hygiene, and error handling (`INVALID_KEY`, `QUOTA_EXHAUSTED`, `MODEL_UNAVAILABLE`, `RATE_LIMIT`).

---

## Product Tour

<table>
<tr>
<td width="50%"><b>Farmer workspace</b><br><img src="docs/img/v1/ui/14-workspace-farmer-desk.png" alt="Farmer workspace showing incoming offer, draft, activity, recorded produce and dated market references" width="420"><br><sub>Offers, inventory, decisions and dated market references in one role-scoped workspace.</sub></td>
<td width="50%"><b>Market guidance with Wishu</b><br><img src="docs/img/v1/live/wishu_voice_market.png" alt="Hackathon capture showing Wishu transcript and a historical Hyderabad tomato reference of ₹18 per kg" width="420"><br><sub>Hackathon capture: spoken query and sourced historical reference, never an offer.</sub></td>
</tr>
<tr>
<td><b>Recorded commercial agreement</b><br><img src="docs/img/v1/ui/13-agreement-receipt-farmer-desk.png" alt="Recorded potato agreement receipt: 300 kg at ₹23 per kg, ₹6,900 total, terms version v2" width="420"><br><sub>Exact integer-paise terms and durable receipt; not proof of payment or delivery.</sub></td>
<td><b>Beyond the agreement (planned ecosystem)</b><br><img src="docs/img/v1/ui/23-beyond-agreement-desk.png" alt="Agreement receipt displaying ten clearly labelled planned ecosystem extensions" width="420"><br><sub>Future logistics, settlement, quality, financing and invoicing integrations — explicitly inactive.</sub></td>
</tr>
</table>

---

## Architecture

```mermaid
flowchart LR
  UI["React 19 + TypeScript + Vite<br/>Voice Live PCM Worklet · EN/HI/TE"]
  API["FastAPI (non-root container)<br/>Same-origin API & Static UI"]
  PG["PostgreSQL 16<br/>Alembic 001–008 · Persistent Volume"]
  SNAP["Historical Snapshot<br/>5,700 Agmarknet rows (2026-11-29)"]
  AI{"AI_PROVIDER"}
  OFF["Offline Deterministic<br/>Wishu Tools (Default)"]
  GEM["Gemini Developer API<br/>BYOK Text + Live Audio"]
  OLL["Local Ollama<br/>Optional Text LLM"]

  UI <-->|HTTP + WS| API
  API <--> PG
  SNAP -.->|SHA-256 verified seed| PG
  API --> AI
  AI -->|offline| OFF
  AI -->|gemini| GEM
  AI -->|ollama| OLL
```

### Key Technical Guarantees

- **Strict units & money:** Whole kilograms (`int`), integer paise (`int`), and explicit human-review hash verification.
- **Atomic bilateral agreements:** Both parties must approve identical `terms_version`; stock decrements and immutable receipts commit in a single PostgreSQL transaction with idempotency keys and `REPEATABLE READ` / `FOR NO KEY UPDATE` guards.
- **Persistent general conversation memory:** `008_conversation_memory` stores actor-owned multi-channel (`HTTP` / `LIVE`) turns, `memory_summary`, and `memory_state` preferences with retention expiry.
- **Security & privacy:** `x-goog-api-key` header only (never URL query strings, frontend bundles, or logs), CSRF + Origin + Host boundary enforcement, Argon2 passwords, HttpOnly cookies, and strict cross-account isolation (`403`/`404`).

---

## Configuration Snapshot

Copy `.env.example` to `.env`:

```env
APP_ENV=local
APP_PORT=8080
AI_PROVIDER=offline
ALLOW_PAID_PROVIDERS=false

GEMINI_API_KEY=
GEMINI_TEXT_MODEL=gemini-2.5-flash-lite
GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025

OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=

MARKET_LIVE=false
AGMARKNET_API_KEY=
POSTGRES_PASSWORD=
SEED_DEMO_DATA=false
SEED_DEMO_PASSWORD=
VOICE_SESSION_MAX_MINUTES=10
```

See [docs/SELF_HOSTED_SETUP.md](docs/SELF_HOSTED_SETUP.md) for the complete reference table.

---

## Test Results

Detailed `PASS` / `FAIL` / `NOT VERIFIED` acceptance matrix: [docs/FINAL_RELEASE_VALIDATION.md](docs/FINAL_RELEASE_VALIDATION.md).

- **Docker Compose end-to-end (GitHub Actions `ubuntu-latest`, run [`50386198751`](https://github.com/mahesh-mettireddy/mandivoice/actions/runs/50386198751)):** **PASS (`1m35s`)** — multi-stage build, `alembic 008`, `5,700` rows (`2026-11-29`), `demo_seed`, SPA + health checks, `offline` capabilities, `500 kg` Tomato plan (`₹12,400` total, `₹600` unused), privacy isolation, Wishu offline market lookup + idempotency, offer → counter → bilateral approvals → 1 agreement (`₹4,800`, `200 kg`, matching receipt hash) → stock decrement (`300 → 100 kg`), **PostgreSQL persistence across `docker compose restart db app`**, and container log secret check.
- **Measured Docker footprint:** `mandivoice-local:latest` **`932 MB`** + `postgres:16-alpine` **`435 MB`** (down from `680 MB` on `postgres:16-bookworm`) + `70.91 MB` DB volume = **`~1.44 GB` runtime** (`1.713 GB` build cache, reclaimable).
- **Backend unit & integration (`pytest` on PG 16 / `008`):** `269 passed, 0 failed` (including `offline`, `gemini` BYOK, `ollama`, error-classification, and rate-limiter tests).
- **Lint & static typing:** `ruff check` — 0 errors; `mypy --platform linux` — 0 errors across all 12 modified/new files.
- **Frontend build:** `tsc --noEmit && vite build` — passed (`3.76s`).
- **Playwright C1 browser specs (`AI_PROVIDER=offline`):** `13 passed (53.0s), 0 failed`.
- **Secret scan:** `0` tracked credential files, `0` hardcoded passwords or API keys.
- **Explicitly unverified in this release:** Live Google AI Studio BYOK calls (`GEMINI_API_KEY` text & Live audio) were **not verified** because no BYOK key was supplied in CI/closure; unit/contract checks pass and historical Vertex AI live tests passed on `v1.0.0-hackathon`.

---

## Hackathon Archive & Cloud Shutdown

- **Hackathon milestone:** Scaler × Wispr Flow Hackathon (final deployed revision `mandivoice-app-00025-2w7`, Git tag [`v1.0.0-hackathon`](https://github.com/mahesh-mettireddy/mandivoice/releases/tag/v1.0.0-hackathon) at `61c2ec932c170098ad559da868b3550e24dc8093`).
- **Cloud decommissioning:** All GCP resources in dedicated project `mandivoice` (`790504924495`) were deleted, billing was unlinked (`billingEnabled: false`), and project deletion was requested (`DELETE_REQUESTED`) at `2026-12-18T19:55:27Z`. Full audit: [docs/CLOUD_DECOMMISSION_REPORT.md](docs/CLOUD_DECOMMISSION_REPORT.md).
- **Archived cloud files:** `docker-compose.yml`, `compose.google.yaml`, `compose.evidence.yaml`, `compose.market.yaml`, and prior Cloud Run/Vertex notes under `docs/` are preserved as historical documentation only.

## Licence & Attribution

Licensed under the [Apache License 2.0](LICENSE). Historical market snapshot sourced from Agmarknet (`data.gov.in`) via `api.dharun.dev` (`data/snapshots/manifest.json`). Demo accounts, listings, and receipts are synthetic.
