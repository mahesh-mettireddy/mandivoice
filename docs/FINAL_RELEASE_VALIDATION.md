# MandiVoice — Final Release Validation Report

**Release branch:** `feat/self-hosted-release` (branched from hackathon tag `v1.0.0-hackathon` / `61c2ec932c170098ad559da868b3550e24dc8093`)
**Validation date:** `2026-12-18` (UTC)

Status labels follow strict evidence rules: **`PASS`** (verified directly by command/output in this release cycle), **`FAIL`** (failed check), **`NOT VERIFIED`** (could not be executed in this environment; reason stated explicitly).

---

## Acceptance Matrix

| # | Check | Status | Evidence |
|---|---|---|---|
| 1 | Docker Compose configuration syntax (`compose.yaml`) | **PASS** | `docker compose -f compose.yaml config --quiet` exited `0` (`COMPOSE_YAML_VALID`) |
| 1b | Live Docker container image build & `docker compose up --build -d` | **NOT VERIFIED** | Docker CLI (`29.9.3`) & Compose (`v5.7.0`) are installed, but the Docker Desktop daemon (`npipe:////./pipe/dockerDesktopLinuxEngine`) was not running in this Windows session. Start Docker Desktop and run `docker compose up --build -d`. |
| 2 | Application startup without any API key or GCP credentials | **PASS** | Clean-DB test run with `AI_PROVIDER=offline`, `ALLOW_PAID_PROVIDERS=false`, `MARKET_LIVE=false`, and all GCP/Gemini env vars unset returned `200` on `/api/v1/health/live`, `401` unauth / `200` auth on `/api/v1/health/ready`, and `mode: STRUCTURED` / `simulated: true`. |
| 3 | Database migrations (`001` → `008`) & idempotent seed initialization | **PASS** | Fresh empty PostgreSQL 16 DB `mandivoice_selfhost_check`: `alembic upgrade head` → `008 (head)`; `adapters.farmer_data` inserted `5,700` historical observations (`2026-11-29`); `adapters.demo_seed` executed **twice** cleanly creating 3 synthetic demo accounts (`demo_farmer_1`, `demo_farmer_2`, `demo_buyer_1`). |
| 4 | Farmer authentication & produce listing | **PASS** | Covered by `demo_seed` publish flow + `tests/integration/test_supply_agreement_http.py` + `tests/integration/test_buyer_http.py` + Playwright `c1-flow.spec.ts` (all passed). |
| 5 | Buyer authentication & procurement | **PASS** | `demo_buyer_1` login (including simulated Docker bridge peer `172.18.0.1` with `MV_DOCKER_LOCAL=1`) + `POST /api/v1/buyer/goals/{id}/plan` returned `200`. |
| 6 | Original 500 kg multi-seller procurement scenario | **PASS** | Fresh DB run: `qty_kg: 500`, `shortage_kg: 0`, `total_paise: 1240000` (**₹12,400**), `unused_budget_paise: 60000` (**₹600**), 2 selected lots (`300 kg @ ₹24/kg` + `200 kg @ ₹26/kg`). |
| 7 | Negotiation, approvals, agreement creation & receipt generation | **PASS** | Covered by full `269/269` pytest suite (including `test_agreement_integrity.py`, `test_supply_agreement_http.py`, `test_buyer_http.py`) and Playwright `c1-wishu.spec.ts` / `c1-flow.spec.ts`. |
| 8 | Stock decrement & transaction consistency | **PASS** | Full PostgreSQL integration suite (`269 passed, 0 failed`). |
| 9 | Duplicate-request protection (idempotency) | **PASS** | Clean-DB replay with identical `Idempotency-Key` & `client_turn_id` returned identical `request_id` (`200` + `200`); covered across commercial routes in pytest. |
| 10 | Role-based authorization & private budget isolation | **PASS** | Clean-DB check confirmed `demo_farmer_1` receives `403`/`404` on `demo_buyer_1`'s goal; full isolation verified across pytest (`269/269`). |
| 11 | Persistent data across container restarts | **NOT VERIFIED** | `compose.yaml` defines named volume `mandivoice_pgdata:/var/lib/postgresql/data`; live container restart not executed because Docker Desktop daemon was not running. |
| 12 | Historical market-data mode (`MARKET_LIVE=false`) | **PASS** | `capabilities.market_live: false`; Wishu offline turn `"What is tomato market price?"` returned `MARKET` card from bundled `2026-11-29` snapshot (`5,700` rows, SHA-256 verified). |
| 13 | Gemini Developer API (BYOK) text integration | **PASS (unit/contract)** / **NOT VERIFIED (live key)** | Unit tests verify `GeminiAPIKeyTransport` uses `x-goog-api-key` header only, sets `api_mode="developer_api"`, targets `generativelanguage.googleapis.com`, and never falls back to Vertex. Live AI Studio key call was not run in this session (no BYOK key supplied). Historical Vertex AI `gemini-3.5-flash-lite` end-to-end tests passed prior to decommissioning (`v1.0.0-hackathon`). |
| 14 | Real Gemini Live integration (BYOK) | **NOT VERIFIED (BYOK live key)** | `wishu_live.py` supports `genai.Client(api_key=...)` with `GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025` (unit-verified). Historical Vertex AI Gemini Live (`1,167,656` 24 kHz audio bytes, `112` playback buffers, EN/HI/TE flows) passed on `v1.0.0-hackathon` prior to GCP shutdown. |
| 15 | Missing, rejected (`401`/`403`), unavailable (`404`), and quota/rate (`429`) credentials | **PASS** | Verified in `tests/unit/test_ai_providers.py` (`MISSING_KEY`, `INVALID_KEY`, `MODEL_UNAVAILABLE`, `QUOTA_EXHAUSTED`, `RATE_LIMIT`, `PAID_DISABLED`, per-actor sliding-window limiter). |
| 16 | Offline operation without external runtime AI requests | **PASS** | Verified in clean-DB check (`ai_provider: "offline"`, `ai_mode: "OFFLINE_DEMO"`, `simulated: true`, `llm: false`, `native_live: false`) and `test_offline_default_makes_no_external_calls`. |
| 17 | Secret scanning | **PASS** | `git ls-files` check found zero tracked `.env`, `.pem`, `.key`, or credential JSON files; regex scan across backend/frontend/Compose found zero API keys or private keys. |
| 18 | Absence of mandatory GCP dependencies | **PASS** | App starts, migrates, seeds, authenticates, serves UI, and completes commercial workflows with zero `GOOGLE_*` env vars, zero ADC file, and `ALLOW_PAID_PROVIDERS=false`. |

---

## Automated Checks Executed on `feat/self-hosted-release`

- **`ruff check`** (all 12 modified/new backend + test files): **0 errors** (`All checks passed!`)
- **`mypy --platform linux`** (all 12 modified/new backend + test files): **0 errors** (`Success: no issues found in 12 source files`)
- **`pytest -q tests/unit tests/integration`** (PostgreSQL 16 + migration `008`): **`269 passed, 0 failed`** (`1` Starlette deprecation warning)
- **`npm --prefix frontend run build`** (`tsc --noEmit && vite build`): **passed** (`built in 3.76s`)
- **Playwright C1 browser specs** (`c1-conversation.spec.ts`, `c1-flow.spec.ts`, `c1-native.spec.ts`, `c1-wishu.spec.ts` against `127.0.0.1:8012`, `AI_PROVIDER=offline`): **`13 passed (53.0s), 0 failed`**.

---

## Cloud Decommissioning Status

Verified complete at `2026-12-18T19:55:27Z` — see [CLOUD_DECOMMISSION_REPORT.md](CLOUD_DECOMMISSION_REPORT.md).
- `billingEnabled: false`
- `lifecycleState: DELETE_REQUESTED`
- Former URL `https://mandivoice-app-u2ortcizsa-el.a.run.app/api/v1/health/live` → `HTTP 404 Not Found`
