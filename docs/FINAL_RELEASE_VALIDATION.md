# MandiVoice — Final Release Validation Report

**Release branch:** `feat/self-hosted-release` (branched from hackathon tag `v1.0.0-hackathon` / `61c2ec932c170098ad559da868b3550e24dc8093`)
**Validation date:** `2026-12-18` (UTC)

Status labels follow strict evidence rules: **`PASS`** (verified directly by command/output in this release cycle), **`FAIL`** (failed check), **`NOT VERIFIED`** (could not be executed in this environment; reason stated explicitly).

---

## Acceptance Matrix

| # | Check | Status | Evidence |
|---|---|---|---|
| 1 | Docker Compose configuration syntax (`compose.yaml`) | **PASS** | `docker compose config --quiet` exited `0` (verified locally and in GitHub Actions run [`50386198751`](https://github.com/mahesh-mettireddy/mandivoice/actions/runs/50386198751)) |
| 1b | Live Docker container image build & `docker compose up --build -d` | **PASS** | Verified on clean `ubuntu-latest` runner in GitHub Actions run [`50386198751`](https://github.com/mahesh-mettireddy/mandivoice/actions/runs/50386198751) (commit `e198618`, `1m35s`): `mandivoice-local:latest` built (`932 MB`), `postgres:16-alpine` pulled (`435 MB`), `migrate` completed (`008`, `5,700` rows, `demo_seed`), `app` reached `healthy` on `127.0.0.1:8080`, SPA `<div id="root">` served `200`. |
| 2 | Application startup without any API key or GCP credentials | **PASS** | Verified both in local clean-DB run and inside Docker Compose CI run `50386198751` with `AI_PROVIDER=offline`, `ALLOW_PAID_PROVIDERS=false`, `MARKET_LIVE=false`, and all GCP/Gemini env vars unset: `200` on `/api/v1/health/live`, `401` unauth / `200` auth on `/api/v1/health/ready`, `ai_provider: "offline"`, `ai_mode: "OFFLINE_DEMO"`, `simulated: true`. |
| 3 | Database migrations (`001` → `008`) & idempotent seed initialization | **PASS** | Verified on empty local PostgreSQL 16 DB (`mandivoice_selfhost_check`, double `demo_seed` idempotent) AND inside Docker Compose CI run `50386198751`: `alembic_version = 008`, `5,700` observations (`2026-11-29`), `Demo seed ready: demo_farmer_1, demo_farmer_2, demo_buyer_1 (local-only synthetic accounts).` |
| 4 | Farmer authentication & produce listing | **PASS** | Covered by `demo_seed` publish flow + `tests/integration/test_supply_agreement_http.py` + `tests/integration/test_buyer_http.py` + Playwright `c1-flow.spec.ts` + Docker Compose CI run `50386198751`. |
| 5 | Buyer authentication & procurement | **PASS** | `demo_buyer_1` login (local simulated Docker bridge peer `172.18.0.1` + real Docker Compose bridge in CI run `50386198751`) + `POST /api/v1/buyer/goals/{id}/plan` returned `200`. |
| 6 | Original 500 kg multi-seller procurement scenario | **PASS** | Verified locally and in Docker Compose CI run `50386198751` (`PLAN_500KG=PASS`): `qty_kg: 500`, `shortage_kg: 0`, `total_paise: 1240000` (**₹12,400**), `unused_budget_paise: 60000` (**₹600**), 2 selected lots (`300 kg @ ₹24/kg` + `200 kg @ ₹26/kg`). |
| 7 | Negotiation, approvals, agreement creation & receipt generation | **PASS** | Verified in Docker Compose CI run `50386198751` (`offer → counter @ ₹24/kg → buyer approve [no agreement] → seller approve [1 agreement]`, matching buyer & seller receipt `terms.total_paise = 480000`, `terms.qty_kg = 200`, identical `terms.terms_hash`, `id=39cc2ff3-1661-470d-832f-88f5fb1c0317`), plus `269/269` pytest and Playwright C1 specs. |
| 8 | Stock decrement & transaction consistency | **PASS** | Verified in Docker Compose CI run `50386198751` (`remaining_kg=100` from `300 kg` initial stock) and full PostgreSQL integration suite (`269 passed, 0 failed`). |
| 9 | Duplicate-request protection (idempotency) | **PASS** | Verified locally and in Docker Compose CI run `50386198751` (`WISHU_OFFLINE_MARKET_AND_IDEMPOTENCY=PASS`: identical `Idempotency-Key` & `client_turn_id` returned identical `request_id`). |
| 10 | Role-based authorization & private budget isolation | **PASS** | Verified locally and in Docker Compose CI run `50386198751` (`PRIVACY_ISOLATION=PASS`: `demo_farmer_1` received `403`/`404` on `demo_buyer_1`'s private goal); full isolation verified across pytest (`269/269`). |
| 11 | Persistent data across container restarts | **PASS** | Verified in Docker Compose CI run `50386198751`: after `docker compose restart db app` and waiting for `healthy`, PostgreSQL volume `mandivoice_pgdata` retained `agreements=1` and `remaining_qty_kg=100` (`AFTER_RESTART agreements=1 remaining_kg=100`). |
| 12 | Historical market-data mode (`MARKET_LIVE=false`) | **PASS** | Verified locally and in Docker Compose CI run `50386198751`: `capabilities.market_live: false`; Wishu offline turn `"What is tomato market price?"` returned `MARKET` card from bundled `2026-11-29` snapshot (`5,700` rows, SHA-256 verified). |
| 13 | Gemini Developer API (BYOK) text integration | **PASS (unit/contract)** / **NOT VERIFIED (live key)** | Unit tests verify `GeminiAPIKeyTransport` uses `x-goog-api-key` header only, sets `api_mode="developer_api"`, targets `generativelanguage.googleapis.com`, and never falls back to Vertex. Live AI Studio key call was not run in this session (no BYOK key supplied). Historical Vertex AI `gemini-3.5-flash-lite` end-to-end tests passed prior to decommissioning (`v1.0.0-hackathon`). |
| 14 | Real Gemini Live integration (BYOK) | **NOT VERIFIED (BYOK live key)** | `wishu_live.py` supports `genai.Client(api_key=...)` with `GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025` (unit-verified). Historical Vertex AI Gemini Live (`1,167,656` 24 kHz audio bytes, `112` playback buffers, EN/HI/TE flows) passed on `v1.0.0-hackathon` prior to GCP shutdown. |
| 15 | Missing, rejected (`401`/`403`), unavailable (`404`), and quota/rate (`429`) credentials | **PASS** | Verified in `tests/unit/test_ai_providers.py` (`MISSING_KEY`, `INVALID_KEY`, `MODEL_UNAVAILABLE`, `QUOTA_EXHAUSTED`, `RATE_LIMIT`, `PAID_DISABLED`, per-actor sliding-window limiter). |
| 16 | Offline operation without external runtime AI requests | **PASS** | Verified in clean-DB check and Docker Compose CI run `50386198751` (`ai_provider: "offline"`, `ai_mode: "OFFLINE_DEMO"`, `simulated: true`, `llm: false`, `native_live: false`) and `test_offline_default_makes_no_external_calls`. |
| 17 | Secret scanning & container log hygiene | **PASS** | `git ls-files` & regex scan found zero tracked `.env`, `.pem`, `.key`, credential JSON files, or hardcoded demo/DB passwords (prior placeholder literals removed from all docs, Compose files, and `demo_seed.py`). CI run `50386198751` confirmed `POSTGRES_PASSWORD` did not appear in `app` logs. |
| 18 | Absence of mandatory GCP dependencies | **PASS** | App builds, migrates, seeds, authenticates, serves UI, and completes commercial workflows inside Docker Compose and natively with zero `GOOGLE_*` env vars, zero ADC file, and `ALLOW_PAID_PROVIDERS=false`. |

---

## Measured Docker Image Sizes & Storage Requirements

Measured directly on the GitHub Actions `ubuntu-latest` runner during run [`50386198751`](https://github.com/mahesh-mettireddy/mandivoice/actions/runs/50386198751):

| Artifact | Size | Notes |
|---|---|---|
| `mandivoice-local:latest` | **`932 MB`** | Multi-stage build shared by `app` and `migrate` (Python 3.11 slim, `.venv` without `uv`/cache, `ffmpeg`/`ffprobe`, `google-genai`, built React UI) |
| `postgres:16-alpine` | **`435 MB`** | Optimized database image (saved **`245 MB`** vs `postgres:16-bookworm` at `680 MB`, measured in run `50385200893`) |
| `mandivoice_pgdata` (volume) | **`70.91 MB`** | PostgreSQL 16 DB + 5,700 historical Agmarknet rows + seeded demo fixtures |
| Build cache (initial build) | **`1.713 GB`** | Reclaimable via `docker builder prune` |
| **Total steady-state runtime** | **`~1.44 GB`** | Images + DB volume (`~3.15 GB` peak during initial build with cache) |

For machines with tighter disk limits, see the **Lightweight Non-Docker Installation** section in [SELF_HOSTED_SETUP.md](SELF_HOSTED_SETUP.md#lightweight-non-docker-installation-low-disk-space). Ollama remains strictly optional with zero automatic model downloads.

> **Temporary CI cleanup:** After verification succeeded in run `50386198751`, the temporary `.github/workflows/self-hosted-release-ci.yml` workflow was removed so no ongoing Actions runs or minutes are consumed.

---

## Automated Checks Executed on `feat/self-hosted-release`

- **Docker Compose end-to-end validation (GitHub Actions `ubuntu-latest`):** run [`50386198751`](https://github.com/mahesh-mettireddy/mandivoice/actions/runs/50386198751) — **PASS (`1m35s`)**
- **`ruff check`** (all 12 modified/new backend + test files prior to doc/CI polish): **0 errors** (`All checks passed!`)
- **`mypy --platform linux`** (all 12 modified/new backend + test files prior to doc/CI polish): **0 errors** (`Success: no issues found in 12 source files`)
- **`pytest -q tests/unit tests/integration`** (PostgreSQL 16 + migration `008` prior to doc/CI polish): **`269 passed, 0 failed`** (`1` Starlette deprecation warning)
- **`npm --prefix frontend run build`** (`tsc --noEmit && vite build`): **passed** (`built in 3.76s`)
- **Playwright C1 browser specs** (`c1-conversation.spec.ts`, `c1-flow.spec.ts`, `c1-native.spec.ts`, `c1-wishu.spec.ts` against `127.0.0.1:8012`, `AI_PROVIDER=offline`): **`13 passed (53.0s), 0 failed`**.

---

## Cloud Decommissioning Status

Verified complete at `2026-12-18T19:55:27Z` — see [CLOUD_DECOMMISSION_REPORT.md](CLOUD_DECOMMISSION_REPORT.md).
- `billingEnabled: false`
- `lifecycleState: DELETE_REQUESTED`
- Former URL `https://mandivoice-app-u2ortcizsa-el.a.run.app/api/v1/health/live` → `HTTP 404 Not Found`
