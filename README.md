<h1 align="center">MandiVoice</h1>

<p align="center"><b>Your produce. Your price. Your voice.</b><br>
A voice-first agricultural commerce workspace for Indian farmers and buyers.<br>Speak naturally. Plan intelligently. Approve every agreement.</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence: Apache-2.0" src="https://img.shields.io/badge/licence-Apache--2.0-1E7A4C"></a>
  <img alt="PostgreSQL 16" src="https://img.shields.io/badge/database-PostgreSQL%2016-2E4A7D">
  <img alt="Status: release hold" src="https://img.shields.io/badge/release-on%20hold%20(acceptance%20pending)-D2432A">
  <img alt="UI: English, Hindi, Telugu" src="https://img.shields.io/badge/UI-en%20%7C%20hi%20%7C%20te-F2A900">
</p>

<p align="center">
  <a href="#live-demo">Live Demo</a> ·
  <a href="#why-voice">Why voice</a> ·
  <a href="#product-tour">Product tour</a> ·
  <a href="#what-v1-does">What V1 does</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#the-twelve-modules">Modules</a> ·
  <a href="#market-data-provenance">Market data</a> ·
  <a href="#run-it-locally">Run it</a> ·
  <a href="#acceptance-status">Acceptance</a>
</p>

<p align="center"><a href="https://mandivoice-app-u2ortcizsa-el.a.run.app"><b>Open the live demo ↗</b></a> · <a href="#product-tour">Explore the product</a></p>

<p align="center"><img src="docs/img/v1/ui/09-procurement-allocation-desk.png" alt="Actual MandiVoice buyer workspace: 600 kg potato goal, 500 kg allocated across two suppliers for ₹11,400, ₹3,600 unused budget and an explicit 100 kg supply shortfall" width="820"></p>
<p align="center"><sub>Actual browser capture from the V1 QA workspace: a constrained procurement plan with an explicit supply gap. Screenshots use demo accounts and may predate the current source revision.</sub></p>

## Live Demo

[Open MandiVoice on Google Cloud Run](https://mandivoice-app-u2ortcizsa-el.a.run.app)

Cloud Run service `mandivoice-app` · project `mandivoice` · region `asia-south1`. [PR #3](https://github.com/mahesh-mettireddy/mandivoice/pull/3) has merged into `main`, including the hands-free session implementation. The hosted revision may still be older; the final redeployment and physical-device acceptance are pending.

Choose a farmer or buyer account and ask Wishu about a crop. Try “I have 500 kg of tomatoes to sell,” then “24 rupees per kg” when asked for the price. Continue supplying missing terms, review the saved draft and explicitly authorize publication. Use **Type instead** if microphone access is unavailable.

The integrated source combines the voice-first workspace, [record selection and context](https://github.com/mahesh-mettireddy/mandivoice/pull/5), conversational follow-ups, [commercial input safeguards](https://github.com/mahesh-mettireddy/mandivoice/pull/6) and a bounded hands-free voice session. Release approval remains pending.

## Why voice

**Voice is the interface. Commerce intelligence is the product.** Wishu converts ordinary speech into structured work, not just a transcript. Farmers and buyers can state their intent, supply multiple details in one utterance and answer targeted follow-up questions. The backend performs repeatable calculations and validates commercial state; people retain control of consequential decisions.

| Manual activity | What MandiVoice does |
|---|---|
| Navigate forms and enter crop, quantity, rate and dates separately | Extract known terms, retain task context and collect missing fields |
| Search and compare eligible suppliers | Retrieve compatible lots and apply stock, locality and collection constraints |
| Calculate quantities, spend and remaining budget | Compute bounded multi-supplier allocations and exact totals |
| Reconcile changed negotiation terms | Maintain current terms versions, review and consent state |
| Reconcile inventory and record agreement | Commit stock and agreement atomically after both approvals |

These are examples of work delegated to the software, not a measured click-count or time-saving percentage. Human review is intentionally retained.

### Procurement example

For a 500 kg tomato requirement capped at ₹13,000, a verified demo seed scenario allocated 300 kg at ₹24/kg and 200 kg at ₹26/kg: **₹12,400 total, ₹600 unused budget**. This is a separate scenario from the potato screenshot above. Plans do not reserve inventory or create agreements; each binding trade requires current bilateral approval.

## Status at a glance

| Area | State of integrated V1 source |
|---|---|
| Local same-origin runtime (FastAPI serving the built React UI, PostgreSQL 16) | Runs on `http://127.0.0.1:8010`. Independently started on Debian/PG16.16 (`EMERGENT_COMPATIBILITY.md`) and activated on Windows + WSL PG16.16 |
| Database schema | 7 Alembic revisions (`001_identity` … `007_action_lookup`), applied to an empty PostgreSQL 16.16 database |
| Market data | 5,700 genuine Agmarknet observations from the bundled snapshot dated 29 Nov 2026 (`52` enabled commodities, `301` aliases, `195` varieties; snapshot across 51 commodities, 538 markets, 20 states). Shown as **Historical** with their age, never as offers |
| Wishu (typed text) | Works both with and without an AI provider, through deterministic, role-scoped tools |
| Live market refresh | **Blocked (A06).** Reading `mandivoice-market-api-key` succeeds, `MARKET_LIVE=0` is enforced for the demo, and live upstream refresh remains unverified (`A06`). The app serves the bundled historical snapshot |
| Google APIs (Gemini, STT v2, TTS v1) | **Earlier owner verification on project `mandivoice` via ADC:** Vertex Gemini `gemini-3.5-flash-lite` (`asia-south1`, `13/13` EN/HI/TE structured turns), Google STT v2 `chirp_2` (`asia-southeast1`, `en`/`hi`/`te`), Google TTS v1 (`en-IN-Standard-A`, `hi-IN-Standard-A`, `te-IN-Standard-A`) |
| Voice inside the app (Chrome `MediaRecorder` → Google STT → Gemini → Tool → Google TTS) | **Earlier synthetic-audio checks passed across `en`, `hi`, and `te`** on the redesigned voice-first Home (`143,232` / `141,120` / `165,120` MP3 bytes automatic playback, zero console/page errors). **Physical human microphone testing (`en`/`hi`/`te`) remains pending** |
| Regression evidence | See [Acceptance status](#acceptance-status) for the revision and test scope. |
| Browser journey (live Google + independent QA) | Two-party commercial signature demo passed end to end on `http://127.0.0.1:8010` (with live Google + Wishu) and in Emergent's HTTPS QA ([browser QA](docs/reviews/EMERGENT_BROWSER_QA.md)): draft → publish → `500 kg` goal → multi-supplier plan → exclusion preview → partial consent → counteroffer (`250 kg @ ₹24/kg`) → v2 re-consent → bilateral approvals → 1 agreement (`₹6,000`), stock `300 → 50 kg` |
| Release | Pending physical microphone checks, deployment verification and independent sign-off. |

## What V1 does

MandiVoice is a voice-first, two-role marketplace workspace for farmers (sellers) and buyers in English (`en`), Hindi (`hi`), and Telugu (`te`).

- **Wishu voice and text.** Start a bounded voice session: automatic end-of-speech submission, response playback and playback-gated resumption of listening are implemented in `main`. Manual finish/stop and typed fallback remain available. Five consecutive hands-free turns passed controlled browser tests; live physical-device and Google end-to-end latency verification remain pending.
- **Discuss a record.** Select a listing or offer from a card, check the selected record and version, or clear the selection. Wishu asks for missing terms and checks named crops before preparing a review.
- **Commercial input checks.** ₹2,500 per 100 kg means ₹25/kg. The denominator never sets the purchase quantity. A ₹10k budget means ₹10,000. Conflicting units require clarification. In fallback mode, a counteroffer without a selected offer cannot silently edit an active draft.
- **Farmers (`My Workspace`):** Check historical wholesale mandi references for their crop and locality, prepare and publish produce drafts, inspect incoming offers and counter-offers, browse public buyer demand, and track earnings.
- **Buyers (`My Workspace`):** Plan multi-supplier purchases against a private budget cap ("My Plan"), inspect deficit recovery plans, browse published lots, post public demand, request private quotes, compare offers including extra expenses, and track committed orders.
- **Human Review & Authoritative Commit:** Wishu can only *prepare* drafts, plans, and reviews. Every binding commercial action requires an explicit human decision (`ReviewDialog`) showing canonical figures; partial purchase consent is strictly separate from sending an offer; counteroffers void prior approvals and increment terms versions; buyer+seller approvals against matching terms commit one PostgreSQL agreement + stock deduction + identical immutable receipts in a single atomic transaction.

**Drafts are not commitments.** Saving a produce draft, a purchase goal, a partial-purchase consent, or sending an offer or counteroffer persists a record, but none of them binds anyone or moves stock. Only when buyer and seller each approve the *same terms version* is an agreement created. A counteroffer replaces the terms and voids earlier approvals and consent.

**Planned Ecosystem (non-operational):** The `MandiVoice Ecosystem` overview card displays planned future capabilities — Logistics & transport, Tax & compliance, Payments & settlement, Quality assurance, Financial services, Insurance, Storage & warehousing, Advanced market intelligence, Fulfilment & delivery coordination, and Documentation & invoicing — all explicitly marked *"None of these services is active: nothing here moves money, goods, documents or claims."*

## Product tour

The following genuine application captures show the commercial workflows and earlier voice-first UI. They are not generated mockups or proof of the currently hosted revision.

<table>
<tr>
<td width="50%"><b>Farmer workspace</b><br><img src="docs/img/v1/ui/14-workspace-farmer-desk.png" alt="Farmer workspace showing incoming offer, draft, activity, recorded produce and dated market references" width="420"><br><sub>Offers, inventory, decisions and market references in one role-scoped workspace.</sub></td>
<td width="50%"><b>Market guidance with Wishu</b><br><img src="docs/img/v1/live/wishu_voice_market.png" alt="Earlier live deployment showing Wishu transcript and a historical Hyderabad tomato reference of ₹18 per kg" width="420"><br><sub>Earlier hosted capture: spoken query and sourced historical reference, not a live offer.</sub></td>
</tr>
<tr>
<td><b>Recorded commercial agreement</b><br><img src="docs/img/v1/ui/13-agreement-receipt-farmer-desk.png" alt="Recorded potato agreement receipt: 300 kg at ₹23 per kg, ₹6,900 total, terms version v2" width="420"><br><sub>Exact terms and a durable reference; not proof of payment or delivery.</sub></td>
<td><b>Beyond the agreement</b><br><img src="docs/img/v1/ui/23-beyond-agreement-desk.png" alt="Agreement receipt displaying all ten clearly labelled planned ecosystem extensions" width="420"><br><sub>Future logistics, settlement, quality, financing and fulfilment integrations. None is active.</sub></td>
</tr>
<tr>
<td><b>Mobile voice interface (earlier recording UI)</b><br><img src="docs/img/v1/ui/04-listening-mob.png" alt="Earlier mobile Wishu listening state with waveform and manual finish controls" width="220"><br><sub>Actual mobile capture before automatic turn-taking integration.</sub></td>
<td><b>Telugu mobile interface</b><br><img src="docs/img/v1/ui/16-home-te-mob.png" alt="Telugu mobile Wishu interface in a test environment with voice unconfigured and typed fallback enabled" width="220"><br><sub>Localized text fallback in an isolated QA environment.</sub></td>
</tr>
</table>

**Artifacts, not just chat:** private produce drafts, procurement plans, negotiation proposals, commercial reviews, immutable agreement receipts and transaction history. Future specialized providers could use approved commercial terms as inputs for transport, settlement or invoicing without asking users to enter those details again.

[Full V1 screenshot gallery](docs/img/v1/ui/) · [Earlier hosted captures](docs/img/v1/live/) · [Independent browser QA](docs/reviews/EMERGENT_BROWSER_QA.md)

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

  subgraph Optional["Opt-in Google providers · physical mic checks pending"]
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
    R-->>U: APPROVAL_REQUIRED, proposal saved without commitment
    U->>R: Approve or reject using manual controls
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
| M02 | Google voice adapter and MediaRecorder: STT/TTS, ≤30 s / 5 MiB ordinary and ≤10 s / 1 MiB confirmation audio | `adapters/google_speech.py`, `adapters/audio_codec.py`, `frontend/src/audio.ts` | Live STT/TTS APIs and synthetic Chrome MediaRecorder round-trip verified; physical human mic pending (A01, A02) |
| M03 | Wishu harness, persistent history and reversible grounding | `intelligence/`, `adapters/wishu_*` | Live Gemini `gemini-3.5-flash-lite` `13/13` EN/HI/TE structured turns verified; typed fallback works (A03, A04) |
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
- **CSRF and headers.** Every state-changing request needs a CSRF token. The CSP is `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'`, and `X-Frame-Options: DENY` is set. Requests with `Transfer-Encoding` or over the size limit are rejected with 413.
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
export APP_ENV=local COOKIE_SECURE=0 PYTHONPATH=backend:. MARKET_LIVE=0 REVIEW_VOICE_VERIFIED_LOCALES=""

# 3. Schema, then the bundled genuine snapshot
backend/.venv/bin/alembic -c alembic.ini upgrade head          # → revision 007
backend/.venv/bin/python -m adapters.farmer_data               # → "Market observations inserted or updated 5700"

# 4. One same-origin instance
backend/.venv/bin/python -m bootstrap.serve --host 127.0.0.1 --port 8010
```

Open `http://127.0.0.1:8010`. `GET /api/v1/health/live` is public. `GET /api/v1/health/ready` needs a signed-in session. Register one Farmer and one Buyer in two separate browser profiles to try a two-party flow.

**Behind HTTPS:** unset `APP_ENV` and `COOKIE_SECURE`, then set `PUBLIC_BASE_URL=https://<host>`. The front end must present that exact `Host` to the app, because `Host` and `Origin` checks never trust `X-Forwarded-Host` or arbitrary forwarding headers; behind a known reverse proxy, optionally set `TRUSTED_PROXY_IPS` so rate-limit bucketing uses the right-most untrusted `X-Forwarded-For` hop only when the TCP peer is trusted.

**Tests:** `PYTHONPATH=backend:. backend/.venv/bin/pytest -q tests/unit tests/integration`, on a dedicated disposable database. Run rate-limited suites on a fresh database (see the runbook).

**Containers:** `docker-compose.yml` defines `db` (PostgreSQL 16), `migrate` and `app`, with the app published on `127.0.0.1:${APP_PORT:-8010}`. Secrets come from private files. See the runbook and `.env.example`.

## Acceptance status

The [implementation ledger](docs/implementation/STATUS.md) separates local regression checks, earlier provider tests and release gates.

- **Reconciliation checks** on `041d667` combined the `25c3c9e` conversation changes and PR #6. All 235 Python tests passed on a disposable PostgreSQL 16 database. The first browser run passed 24 of 25 checks. After moving the review lock before paint, all six repeated readback and consent checks passed. The complete Chromium rerun passed 25/25 at `afbb29f`. These tests use synthetic audio and isolated accounts.
- **Hands-free session regression** at `b5b0afd`: 10/10 targeted Chromium tests, including five consecutive turns after one start, playback-gated restart and cancellation. Median end-of-input to first response audio was 1.30 s with simulated audio and fixture transcripts/responses. This is not live Google latency or a physical microphone measurement. See the [handoff](https://github.com/mahesh-mettireddy/mandivoice/pull/3#issuecomment-7668886908).
- **Earlier acceptance evidence** at `fe0f1cb` recorded 54 of 69 application/manual obligations passed, 15 unrun and zero failures. The toolkit passed 66 checks and detected 35/35 mutations. These counts apply only to that revision.
- **Activation & regression runs (2026-12-13):** Live Google APIs (`gemini-3.5-flash-lite`, STT v2 `chirp_2`, TTS v1 `Standard-A`), Chrome synthetic-audio round-trips in `en`/`hi`/`te` on the voice-first PR #4 UI (`143,232` / `141,120` / `165,120` MP3 bytes automatic playback, zero console/page errors), `13/13` EN/HI/TE structured Gemini turns, two-profile live signature demo, single-pass combined `pytest` (`206/206` on disposable WSL Linux PostgreSQL 16), `23/23` Playwright C1 specs (on PR #4 `702eb2c`), `npm --prefix frontend run build`, and scoped Ruff (`F,E9`) + `mypy --platform linux` passed.
- **Still NOT_RUN / pending:** final credential classification for three reported generic-password findings, physical human microphone verification in `en`/`hi`/`te`, native-speaker review (`hi`/`te`), live Agmarknet upstream refresh (`A06`), verification of the final Cloud Run revision and database configuration, and independent final release sign-off.
- **Defect register:** 20 clusters (A01–A20). See [`docs/implementation/DEFECT_REGISTER.md`](docs/implementation/DEFECT_REGISTER.md) and [`docs/implementation/STATUS.md`](docs/implementation/STATUS.md).
- **Independent check** (Emergent, 2026-12-13): see [`docs/reviews/EMERGENT_COMPATIBILITY.md`](docs/reviews/EMERGENT_COMPATIBILITY.md) and [`docs/reviews/EMERGENT_BROWSER_QA.md`](docs/reviews/EMERGENT_BROWSER_QA.md); judge walkthrough: [`docs/reviews/JUDGE_DEMO.md`](docs/reviews/JUDGE_DEMO.md). These do not re-score the acceptance obligations above.
- **Independent retest of `69dd26c`** (Emergent, isolated DB, no providers configured): one combined `pytest tests/unit tests/integration` run → **201 passed, 3 failed** (`429` at registration, finding F2; AntiGravity's 204/204 was split across runs). Live Gemini/STT/TTS results above are **AntiGravity-reported and not reproduced by Emergent**. Commercial regression, Produce pagination, hi/te Offers strings and the `font-src` fix were verified independently. See the QA report, section 7.

Measured local observations are recorded in [`docs/implementation/STATUS.md`](docs/implementation/STATUS.md); no production throughput or latency certification is claimed.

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
