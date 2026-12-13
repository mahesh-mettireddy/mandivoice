<h1 align="center">MandiVoice</h1>

<p align="center"><b>Your produce. Your price. Your voice.</b><br>
A multilingual market workspace for Indian farmers and buyers, with Wishu, a guarded conversational assistant.</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence: Apache-2.0" src="https://img.shields.io/badge/licence-Apache--2.0-1E7A4C"></a>
  <img alt="PostgreSQL 16" src="https://img.shields.io/badge/database-PostgreSQL%2016-2E4A7D">
  <img alt="Status: release hold" src="https://img.shields.io/badge/release-on%20hold%20(acceptance%20pending)-D2432A">
  <img alt="UI: English, Hindi, Telugu" src="https://img.shields.io/badge/UI-en%20%7C%20hi%20%7C%20te-F2A900">
</p>

<p align="center">
  <a href="#status-at-a-glance">Status</a> ·
  <a href="#what-v1-does">What V1 does</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#the-twelve-modules">Modules</a> ·
  <a href="#market-data-provenance">Market data</a> ·
  <a href="#run-it-locally">Run it</a> ·
  <a href="#acceptance-status">Acceptance</a>
</p>

<p align="center"><img src="docs/img/v1/mv_prices.jpg" alt="Farmer Market screen: Tomato wholesale references for Salem, Tamil Nadu, labelled Historical, 14 days old, with minimum, modal and maximum rupees per kg and Agmarknet source for each market" width="860"></p>

> **Honest status.** This README describes the V1 candidate on `integration/v1-candidate` at `fe0f1cb`. That build is **not released**. The core local workflow runs on PostgreSQL 16 with genuine historical Agmarknet data. Live Google voice, live AI interpretation, live market refresh, native-speaker review and the full 70-obligation acceptance gate are still open (see [Acceptance status](#acceptance-status)). Earlier R1 material (SQLite, local Qwen and Whisper models, `docker compose up` on port 8000) no longer describes this code. It remains in git history and `docs/` for reference only.

## Status at a glance

| Area | State on `fe0f1cb` |
|---|---|
| Local same-origin runtime (FastAPI serving the built React UI, PostgreSQL 16) | Runs. Independently started from a clean clone on 2026-12-13 ([report](docs/reviews/EMERGENT_COMPATIBILITY.md)) |
| Database schema | 7 Alembic revisions (`001_identity` … `007_action_lookup`), applied to an empty PostgreSQL 16.16 database |
| Market data | 5,700 genuine Agmarknet observations from the bundled snapshot dated 29 Nov 2026 (51 commodities, 538 markets, 20 states). Shown as **Historical** with their age, never as offers |
| Wishu (typed text) | Works without any AI provider, through deterministic, role-scoped tools |
| Live market refresh | **Blocked (A06).** Per the owner's verification evidence, reading the data.gov.in key from the secret store succeeded, but outbound network connectivity to the provider failed. The app therefore serves only the bundled historical snapshot |
| Google API connectivity | Reported by the owner as independently verified (credentials and API reachability for Speech-to-Text / Text-to-Speech). Not reproduced in the Emergent review |
| Voice inside the app (Google STT/TTS wired into Wishu and review cards) | Code present and opt-in. **The integrated in-app voice journey is not verified.** Without a configured provider the UI says "Voice is unavailable for this language" |
| AI interpretation (Gemini on Vertex AI) | Code present and opt-in. **Not live-verified** |
| Automated tests (`tests/unit` + `tests/integration`) | 203 collected: 200 pass in one combined run; 3 fail with `429`. Cause: every integration `TestClient` uses peer `127.0.0.1`, so the whole run shares one registration bucket (60 per 15 min) and the last registrations in `test_wishu_history.py` are refused. That file passes 36/36 on its own |
| Browser journey (independent, 2026-12-13) | Two-party commercial flow passed end to end over HTTPS: draft → publish → goal → allocation → offer → counteroffer → two approvals → exactly one agreement, stock and money reconciled. See [browser QA](docs/reviews/EMERGENT_BROWSER_QA.md) |
| Release | **On hold.** Defect register: 4 clusters BLOCKED, 3 CONFIRMED, 13 PARTIAL, none closed |

## What V1 does

MandiVoice is a two-role marketplace workspace, for farmers (sellers) and buyers, in English, Hindi and Telugu.

- **Farmers** see wholesale mandi references for their crop and home area, draft and publish produce listings, review offers and counter-offers, find public buyer demand, compare offers and track earnings.
- **Buyers** plan purchases against a goal ("My Plan"), find produce, post public demand, request private quotes, compare offers including additional expenses, and follow committed orders.
- **Wishu** is the conversational assistant on every screen. You type, or speak once voice is configured. Wishu answers with structured cards and can only *prepare* actions. Every commitment goes to a human review card, and the person decides.
- **Agreements** are recorded only when both parties approve the same canonical terms. The commit, the stock allocation and the receipt happen in one PostgreSQL transaction.

**Drafts are not commitments.** Saving a produce draft, a purchase goal, a partial-purchase consent, or sending an offer or counteroffer persists a record, but none of them binds anyone or moves stock. Only when buyer and seller each approve the *same terms version* is an agreement created. A counteroffer replaces the terms and voids earlier approvals and consent.

Not included: payments, logistics, KYC, notifications. An agreement is a recorded commitment between two registered users.

<table>
<tr>
<td><img src="docs/img/v1/mv_landing.jpg" alt="Landing and sign-in screen with English, Hindi and Telugu language selector" width="420"></td>
<td><img src="docs/img/v1/mv_farmer_home.jpg" alt="Farmer home with Produce, Market, Offers, Opportunities and Earnings navigation and the Wishu panel" width="420"></td>
</tr>
<tr>
<td><img src="docs/img/v1/mv_register.jpg" alt="Registration with role choice (Farmer or Buyer), username, password and PIN-code locality lookup" width="420"></td>
<td><img src="docs/img/v1/mv_home.jpg" alt="Buyer home with My Plan, Offers, Find produce, Public demand, Private quotes, Compare and Orders, and Wishu text input" width="420"></td>
</tr>
</table>

<sub>Real screenshots of `fe0f1cb`, captured on 2026-12-13 from an independent run against a disposable PostgreSQL 16 database with the bundled snapshot and no AI or voice provider configured. Probe accounts were registered for the capture. Nothing was edited.</sub>

## Architecture

### System

```mermaid
flowchart LR
  subgraph Browser["Browser · React 19 + TypeScript + Vite"]
    UI["Role workspaces<br/>Farmer · Buyer"]
    W["Wishu panel<br/>text · MediaRecorder audio"]
    RC["Review cards<br/>human decisions"]
  end

  subgraph App["FastAPI app · one same-origin process (bootstrap.serve)"]
    HB["HTTP boundary<br/>Host/Origin pinning · CSRF · cookies · CSP · size limits"]
    ID["identity<br/>registration · sessions · RBAC · locality"]
    INT["intelligence<br/>dialogue · numbers · typed tools · gateway"]
    AUTH["authorization<br/>review · spoken challenge · read-back"]
    COM["commerce<br/>supply · demand · procurement · quotes<br/>allocation · comparisons · agreements · collection"]
    MKT["market.reference<br/>freshness-labelled references"]
    OPS["operations<br/>orders · history · inbox · admin telemetry"]
    STATIC["Built SPA (frontend/dist)"]
  end

  subgraph Optional["Opt-in Google providers · not live-verified"]
    STT["Speech-to-Text"]
    TTS["Text-to-Speech"]
    GEM["Gemini on Vertex AI<br/>structured interpretation"]
  end

  subgraph Data["PostgreSQL 16"]
    PG[("Alembic 001–007<br/>identity · commerce · agreements<br/>dialogue · voice evidence")]
  end

  AGM["Agmarknet<br/>data.gov.in · api.dharun.dev mirror<br/>+ bundled dated snapshot"]

  UI --> HB
  W --> HB
  RC --> HB
  HB --> ID & INT & AUTH & COM & OPS & STATIC
  INT --> COM & MKT & OPS
  INT -. "bounded budget, cooldown" .-> STT & TTS & GEM
  AUTH --> COM
  ID & INT & AUTH & COM & MKT & OPS --> PG
  AGM -- "adapters.farmer_data ingest" --> PG
```

### Wishu turn: the model suggests, code decides, a person commits

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant W as Wishu route
  participant G as Gateway (budgets)
  participant M as Gemini (opt-in)
  participant D as Deterministic dialogue + numbers
  participant T as Role-scoped tool registry
  participant R as Review card
  U->>W: text, or audio (≤30 s / 5 MiB)
  opt Voice configured
    W->>G: Google Speech-to-Text
  end
  W->>D: extract crops, quantities, rupees, dates
  opt AI configured
    W->>G: interpret (12 s model / 20 s turn)
    G->>M: structured JSON schema
    M-->>W: ModelInterpretation (validated)
  end
  W->>T: only tools allowed for this role and state
  alt read tool
    T-->>U: InfoCard (market, plan, earnings, history)
  else prepare tool
    T-->>R: proposal with canonical terms + hash
    R-->>U: APPROVAL_REQUIRED, nothing written yet
    U->>R: Approve / Reject (tap, or challenged voice read-back)
  end
  Note over W,T: Model output never carries amounts or identities into a write.<br/>Numbers come from the user's words and the database.
```

### Two-party agreement and transaction integrity

```mermaid
sequenceDiagram
  autonumber
  actor S as Farmer
  actor B as Buyer
  participant A as commerce.agreements
  participant PG as PostgreSQL 16
  B->>A: offer on listing (paise/kg, grams)
  S->>A: counter / accept → proposal with canonical terms
  A->>PG: store terms + terms_hash
  S->>A: approve(terms_hash, idempotency key)
  B->>A: approve(terms_hash, idempotency key)
  A->>PG: BEGIN · lock goal, listing, offer rows (FOR NO KEY UPDATE), then the proposal
  A->>PG: verify both approvals match current hash
  A->>PG: allocate stock · commit agreement · write receipt
  A->>PG: COMMIT (all-or-nothing)
  PG-->>S: Orders + My History
  PG-->>B: Orders + My History
  Note over A,PG: Changed terms void earlier approvals. Replays return the durable outcome.<br/>Money is integer paise, quantity integer grams.
```

## The twelve modules

The module plan comes from the frozen V1 specification (`verification/HANDOFF.md`). The state column summarises `docs/implementation/STATUS.md` and the defect register. It is not a release certificate.

| # | Module | Code | State |
|---|---|---|---|
| M01 | Identity, locality and security: registration, sessions, RBAC, CSRF, loopback/HTTPS cookie policy | `identity/`, `adapters/identity_*`, `adapters/http_boundary.py` | Implemented. Session-isolation work PARTIAL (A07) |
| M02 | Google voice adapter and MediaRecorder: STT/TTS, ≤30 s / 5 MiB ordinary and ≤10 s / 1 MiB confirmation audio | `adapters/google_speech.py`, `adapters/audio_codec.py`, `frontend/src/audio.ts` | Implemented, opt-in. Live provider BLOCKED (A01, A02) |
| M03 | Wishu harness, persistent history and reversible grounding | `intelligence/`, `adapters/wishu_*` | Implemented. Typed interpretation PARTIAL (A03, A04) |
| M04 | Agmarknet market references and locality | `market/reference.py`, `adapters/farmer_data.py` | Snapshot path works. Live refresh BLOCKED: secret access succeeds, provider network connectivity fails (A06) |
| M05 | Supply drafts and listings | `commerce/supply.py`, `features/Market.tsx` | Implemented. Lifecycle CONFIRMED findings open (A08) |
| M06 | Public demands and seller opportunities | `commerce/demand.py` | PARTIAL (A10) |
| M07 | Buyer goals and procurement oracle ("My Plan") | `commerce/procurement.py`, `commerce/allocation.py`, `features/Goals.tsx` | Implemented. Stale-state findings CONFIRMED (A09) |
| M08 | Private quote batches | `commerce/quotes.py`, `features/Quotes.tsx` | PARTIAL (A11) |
| M09 | Arithmetic: proceeds, buyer expenses, offer comparison, earnings | `commerce/comparisons.py`, `features/Earnings.tsx` | PARTIAL (A12) |
| M10 | Human authorization, spoken challenge and evidence binding | `authorization/`, `adapters/voice_review.py`, `adapters/evidence*.py` | Manual review works. Recorded voice authorization BLOCKED (A13), recovery and evidence PARTIAL (A14, A15) |
| M11 | Agreements with real PostgreSQL 16 locks | `commerce/agreements.py`, `migrations/003_agreements` | Implemented. COMP-01..20 race probes passed in the ledger's PG16 runs |
| M12 | Inbox, Orders (committed only), My History, reconciliation, admin telemetry | `operations/read_models.py`, `features/History.tsx` | Implemented. History and telemetry PARTIAL (A16, A19) |

## Market data provenance

- **Source:** Agmarknet, Government of India, published on data.gov.in under the Government Open Data License – India. Read through the public mirror `api.dharun.dev`, or from the official data.gov.in resource when an operator supplies `AGMARKNET_API_KEY_FILE`.
- **Bundled snapshot:** `data/snapshots/mandi-2026-11-29.jsonl.gz`, 5,704 rows, retrieved 2026-11-29T18:06:57Z, source version `291b3d306625`. The SHA-256 in `manifest.json` is `aa0be123…1626cfe`, and the file in this checkout matches it. The importer stores **5,700** observations. The four sub-paise rows are excluded, never rounded.
- **Freshness labels** (`market/reference.py`): `LIVE` (records seen in a live refresh), `RECENT_CACHED` (≤3 days old), `HISTORICAL` (≤30 days old) and `UNAVAILABLE`. Every card shows the report date, age, market, district and source.
- **Never an offer:** the UI states "Wholesale references, not buyer offers. You choose your own price."
- **No synthetic market data** ships in the runtime. Test fixtures live only under `tests/`.

## Security and integrity highlights

- **Same-origin only.** The server serves the SPA and `/api/v1` from one origin, checks Host and Origin against `PUBLIC_BASE_URL` (HTTPS), and ignores forwarding headers by design.
- **Plain HTTP only on loopback.** HTTP with `COOKIE_SECURE=0` is accepted only for `APP_ENV=local` on a loopback host and peer. Every other host needs HTTPS with Secure, HttpOnly session cookies.
- **CSRF and headers.** Every state-changing request needs a CSRF token. The CSP is `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'`, and `X-Frame-Options: DENY` is set. Requests with `Transfer-Encoding` or over the size limit are rejected with 413. Known issue: Vite inlines one small font subset (Plus Jakarta Sans cyrillic-ext, about 1.7 KB) as a `data:` URI, which this CSP blocks. This is harmless for en/hi/te text, but it logs a console violation.
- **Rate limits.** Registration (60 per 15 min), registration lookup (120) and sign-in (120 per address, 15 per username) are fixed-window buckets in PostgreSQL, keyed on the TCP peer address. Because forwarding headers are ignored, every user behind one reverse proxy shares one bucket. See the [browser QA report](docs/reviews/EMERGENT_BROWSER_QA.md#rate-limit-bucket).
- **Exact money and quantities.** Money is stored as integer paise and quantity as integer grams. Sub-paise market rows are excluded on import, never rounded.
- **Voice evidence.** Recordings are encrypted with AES-GCM bound to actor, attempt and purpose, with bounded size, retention markers and a terminal evidence guard (migration 006).
- **Wishu cannot commit.** No decision handler is imported by the tool layer (`intelligence/tools.py`). Prepare tools return proposals, and a person decides on the review card.

## Run it locally

Verified on 2026-12-13 with Debian 12, Python 3.11.18, uv, PostgreSQL 16.16, FFmpeg 5.1 and Node 24.14. The project targets Node 22, and the build also passed on Node 24. See the full [runbook](docs/implementation/RUNBOOK.md).

```bash
# 1. Dependencies from the committed locks, then the UI build
uv sync --project backend --frozen --python 3.11 --group dev --extra voice
npm --prefix frontend ci
npm --prefix frontend run build

# 2. A disposable PostgreSQL 16 database (example: role 'mandivoice', db 'mandivoice_disposable')
export DATABASE_URL='postgresql+psycopg://mandivoice:<password>@127.0.0.1:5432/mandivoice_disposable'
export APP_ENV=local COOKIE_SECURE=0 PYTHONPATH=backend:.

# 3. Schema, then the bundled genuine snapshot
backend/.venv/bin/alembic -c alembic.ini upgrade head          # → revision 007
backend/.venv/bin/python -m adapters.farmer_data               # → "Market observations inserted or updated 5700"

# 4. One same-origin instance
backend/.venv/bin/python -m bootstrap.serve --host 127.0.0.1 --port 8010
```

Open `http://127.0.0.1:8010`. `GET /api/v1/health/live` is public. `GET /api/v1/health/ready` needs a signed-in session. Register one Farmer and one Buyer in two separate browser profiles to try a two-party flow.

**Behind HTTPS:** unset `APP_ENV` and `COOKIE_SECURE`, then set `PUBLIC_BASE_URL=https://<host>`. The front end must present that exact `Host` to the app, because the app does not trust `X-Forwarded-*`.

**Tests:** `PYTHONPATH=backend:. backend/.venv/bin/pytest -q tests/unit tests/integration`, on a dedicated disposable database. Run rate-limited suites on a fresh database (see the runbook).

**Containers:** `docker-compose.yml` defines `db` (PostgreSQL 16), `migrate` and `app`, with the app published on `127.0.0.1:${APP_PORT:-8010}`. Secrets come from private files. See the runbook and `.env.example`.

## Acceptance status

Taken from the implementation ledger ([`docs/implementation/STATUS.md`](docs/implementation/STATUS.md)) without re-scoring:

- **Latest clean acceptance run** (clone `5405323`, PG16.16/007): 50 application/manual obligations PASS, 18 NOT_RUN, 1 FAIL. The failure was OPS_01, caused by Docker VFS exhausting the disk, and it later passed in isolation on the same SHA. Toolkit: 66 checks, 35/35 mutants.
- **Still NOT_RUN:** live Google voice and AI capability, live Agmarknet refresh, native-speaker review in Hindi and Telugu, the two-role Chromium responsive suite on the release target, the owner's chosen-target deployment, and independent release reviews.
- **Defect register:** 20 clusters (A01–A20). BLOCKED: A01 runtime packaging and provider configuration, A02 browser audio playback, A06 live market data, A13 recorded multilingual authorization. CONFIRMED: A05, A08, A09. PARTIAL: the remaining 13.
- **Independent check** (Emergent, 2026-12-13): see [`docs/reviews/EMERGENT_COMPATIBILITY.md`](docs/reviews/EMERGENT_COMPATIBILITY.md) and [`docs/reviews/EMERGENT_BROWSER_QA.md`](docs/reviews/EMERGENT_BROWSER_QA.md); judge walkthrough: [`docs/reviews/JUDGE_DEMO.md`](docs/reviews/JUDGE_DEMO.md). These do not re-score the acceptance obligations above.

No performance or latency figures are claimed for V1. None have been measured on this build.

## Repository map

```
backend/        FastAPI app: identity, intelligence (Wishu), authorization, commerce, market, operations, adapters, bootstrap
frontend/       React 19 + TypeScript + Vite SPA (features/, layouts/, i18n/ for en · hi · te)
migrations/     Alembic revisions 001–007 for PostgreSQL 16
data/snapshots/ Dated, hashed Agmarknet snapshot + manifest
tests/          unit + integration (pytest) and browser specs
verification/   Independent acceptance toolkit: 70 obligations, challenges, mutation suite
docs/           Specs (PRD/FRD/SRD/TRD), implementation ledger, defect register, runbook, reviews
```

## Credits and licence

- Prices: Agmarknet, Government of India, under the Government Open Data License – India.
- Code: Apache-2.0. See [`LICENSE`](LICENSE), [`NOTICE`](NOTICE) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
