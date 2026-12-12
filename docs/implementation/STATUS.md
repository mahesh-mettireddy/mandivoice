# V1 candidate · recovered implementation baseline

This checkpoint preserves the earlier incomplete implementation on top of the Round 2 history and the repository hygiene merge. It has no V1 acceptance status yet.

- Freeze: V1.0 Final Freeze R2, archive SHA-256 cd6a22ff5406a505cd6cd1b90ceae18fa3830a44c48339ff329d9d78b3bcf4ab.
- Round 2: 671cd4a123ef3f00619b7c7c76f0f1a387a3fd93.
- Main at reconciliation: 64d387ed8b92116ce3fd2c3b07bd819183c66bf4.
- Verification handover: cf9f998c4d450b26198a4aadbca1b8515febbee3 on test/v1-final-alignment. 70 obligations mapped. Standalone framework evidence and candidate acceptance are separate.
- Current slice: M09-core exact commercial arithmetic. Next: M10 human decisions and bounded evidence.
- Release acceptance remains pending. M02 live Google voice, M03 live structured interpretation and M04 live market refresh remain unverified. Local evidence is recorded by module below.
- Keep the existing private recovery archive outside the repository. The OpenAPI declaration generator is optional; its output is excluded. The procurement form request types are checked in as source.

## M01 · local boot and identity slice

- Recovered integration baseline: ef47be06c6921b5e37bc8f4c22a68c959c2b409f. M01 branch: feature/v1-m01-identity. The enclosing commit records the tested changes.
- Migration exit 255 reproduced from the original container logs and unreadable owner-only alembic.ini. Corrected Docker permissions, the Alembic path, and native startup. Disposable PostgreSQL 16 clean init and 001 → 003 → 001 → 003 retained the identity fixture. A fresh Compose app and migration completed, revision 003 with 5,700 cached observations, health and UI HTTP checks passed.
- `PYTHONPATH=. pytest -q ../tests/unit/test_identity_contracts.py ../tests/integration/test_identity_http.py ../tests/integration/test_farmer.py ../tests/integration/test_buyer_http.py ../tests/integration/test_supply_agreement_http.py` from backend: 26 passed. Disposable DB only. Scoped Ruff and mypy passed. `npm run build` passed.
- `BASE_URL=http://127.0.0.1:8010 npm exec playwright test -- --config playwright.c1.config.ts c1-flow.spec.ts` from frontend: two passed. The same two passed on the disposable Compose endpoint. Publication assertion uses a dedicated status locator and still requires PUBLISHED and the stock row after reload. Two browser contexts verified role routes, account switching and logout without shared state.
- Focused live AntiGravity AUTH-01/02/03 assertions passed, including invalid role, stale auth, missing CSRF, account boundary, and loopback origin. Invalid LAN bind exits 2 through the supported startup command. The whole standalone toolkit was reviewed separately at its reported verification revision. Full AUTH-04/05/06, H02 historical privacy, broader schema obligations and signature gate remain pending until the dependent modules.
- Elephant review: retained all product tables and the technical auth_attempts limiter. Current app source, migrations and user data boundaries remain separate. No database changes to the previous instance. Goldfish review: split transient/loading status from the durable action outcome in the test, require actual loopback peer for non-Secure cookies, and reject unsafe binds before startup. Rechecked behavior via fresh same-origin local and container tests. These are sequential self-reviews.
- Next: M02 Google-only speech adapters, browser voice lifecycle, locale capability and real configured Google evidence. No provider calls during M01.

## M02 · verified local voice foundation, provider gate blocked

- M01 accepted on a902c4566745f84a06b18e49da9e6328f9708918. AntiGravity T19 integrated at dcc16a399a53214e6931df9c1c33ab97acee9325. Eight targeted toolkit tests passed during integration. No other branch was modified.
- M02 scope: optional Google Cloud STT v2 and TTS v1 adapters, actual container and audio codec validation using FFmpeg, separate 30-second/5 MiB and confirmation 10-second/1 MiB bounds, tested locale configuration, typed fallback, persistent customer microphone entry, capture meter, and stop/cancel/playback lifecycle. Original bytes remain available to a future confirmation evidence workflow. Removed AWS SDK packages from the voice dependency extra.
- `PYTHONPATH=. pytest -q ../tests/unit/test_voice_adapters.py ../tests/integration/test_identity_http.py` from backend: 20 passed (nine M02 checks and 11 identity PostgreSQL checks). Google requests in these tests are synthetic. Real local WebM/Opus and WAV validation covered container, size, duration, source-byte preservation and expected payloads. Scoped Ruff and mypy passed. Frontend build passed.
- `BASE_URL=http://127.0.0.1:8010 npm exec playwright test -- --config playwright.c1.config.ts c1-flow.spec.ts c1-voice.spec.ts` from frontend: three passed. Publication, identity isolation, and real typed fallback passed without a configured Google backend.
- Elephant review: speech goes through the typed provider ports and the existing owner-scoped turn routes. No provider call holds a commercial lock. Playback is based on canonical server responses. Goldfish review: checked invalid containers, MIME mismatch, excessive duration and bytes, malformed provider audio, unsupported locales and absent provider configuration. Local fallbacks never advertise a live commercial success.
- P02 and live G02 voice remain BLOCKED pending owner-verified Google project/model, STT region/locales and TTS voices, structured-output entitlement and native-speaker evidence. Browser capture and hardware interruption on actual devices, bounded voice decision evidence, permanent history and M10 authorization have separate gates. Local tests do not imply any Google API call or completion of M02.
- Next independent scope: M03 owner-scoped persistent text history, safe retention, consented preferences and generation/cancellation verification. Gemini integration remains subject to verified configuration.

## M03 · verified local private history and typed provider contract

- Current M03 branch feature/v1-m03-wishu. Integrated predecessor 4f6431ab45227d8c5c40a6e3e24d25d20eeaa10c. Migration 004 adds typed dialogue columns to turns and an actor-scoped history index. Disposable databases verified clean head and 003 → 004 while preserving an identity fixture. Existing development data remained untouched.
- Wishu persists input, bounded provider transcript, separate edited text, visible reply, locale and task/status. It exposes owned/searchable cursor history in the browser and owner-only deletion. Retention defaults to 30 days, and removes expired content during owner turn activity. Clearing dialogue leaves commercial actions and preserves turn key identity. No ordinary audio storage.
- Optional Google Gemini Vertex structured adapter binds a configured model and exact JSON output schema. Model context includes only the current message, confirmed style and at most four status summaries for the same current task. No guessing unsupported model settings. The application validates role, target and current numerical source quotes before typed service dispatch.
- Scoped checks: 28 passed across Gemini and codec contract tests, real PostgreSQL Wishu storage and identity behavior. Gemini and recognition results in adapter tests used synthetic provider responses. Chromium same-origin checks: three passed including private history display and clear after real typed Wishu, and the existing publication and account-switch flows. Frontend build, targeted lint and scoped mypy passed.
- Elephant self-review covered owner-scoped SQL and no new product table, migration-upgrade preservation, bounded context, separated retention and typed decision boundary. Goldfish self-review checked other-owner cursors and correction, clearing then replay, conflicting key, credential-like text, late cancellation, expired history, malformed output and refusals. No independent reviewer involved.
- H01/H02 have scoped local evidence. H03/H04 remain partial through full integrated memory, policy, backup and evidence-retention checks. P02/live Google, native-speaker behavior and evidence-backed decisions remain blocked or later. Next independent Wave 1 slice is M04 dated market coverage and real fallback, while model configuration remains pending.

## M04 · verified historical market path

- Proprietary user data stays local. The independent market validator verified the bundled AGMARKNET-derived snapshot checksum and 5,704 rows. The import retained 5,700 usable observations across 51 observed commodities, 20 state labels and 247 state/district pairs. The only source date is 2026-11-29. Four invalid range or sub-paise rows were excluded. Results are historical, and coverage varies by crop, grade and locality.
- Added an explicit guard for contradictory source units. The known legacy input contract supplies INR per quintal when its row-level unit is absent. A nonmatching explicit field cannot be converted. Paise per kg remains exact from Decimal and referenced min/modal/max are disclosed.
- Independent market checks: 9 passed. `PYTHONPATH=. pytest -q ../tests/unit/test_farmer_reference.py ../tests/integration/test_farmer.py` from backend: 12 passed on disposable PG16. Coverage includes locality, freshness, comparable observations, exact unit parsing and provider timeout fallback. The real public market mirror request failed at the Cloud proxy with HTTP 403. Live refresh and attribution against a current report remain unverified.
- Elephant self-review confirmed historical evidence does not set the farmer's asking price. Goldfish self-review rejected mismatched units, invalid price ranges and broadening without a visible state/district label. Preserve the historical snapshot and inventory. Next M05 listing lifecycle and stale review.

## M05 · verified manual listing lifecycle

- Retained working seller drafts, exact seller-chosen ask, centralized review, conditional stock and C07 listing parent lock. PostgreSQL test_farmer covers private/foreign drafts, rejection, revision invalidation, renewal without price/stock changes, replacement with cancellation of old offers, and close. The method verifies manual authorization. Voice decision evidence is downstream.
- Extended the Chromium journey to assert published price and stock with the persisted API projection. The existing review must execute before renewal changes the version or close removes the listing. In native Chromium the expanded lifecycle and the account-switch case both passed.
- Elephant self-review checked database and market advisory boundaries. Goldfish self-review checked stale preconditions and compared actual marketplace state before and after approval. Next M07 buyer plan/recovery and independent consent.

## M07 · verified buyer plan and individual offer path

- Retained independent whole-kg allocation, versioned preview/apply, recalculation on availability changes and role-private budget. The buyer navigation now points to My Plan.
- `PYTHONPATH=backend:. pytest -q tests/unit/test_buyer_allocation.py tests/integration/test_buyer_http.py`: 17 passed, including 220 generated small allocation cases, five direct comparisons against the independent handover oracle and disposable PG16-backed API checks.
- The native buyer Chromium test passed. At a cap of ₹186.60 it selects 20 kg at ₹9.33/kg. Partial consent sends no offer and leaves stock at 39 kg. Offer submission records SUBMITTED and produces one OPEN offer, with both approvals false and stock unchanged.
- Elephant self-review checked a private buyer budget cannot leave the offer projection. Goldfish self-review identified that separate reviews have separate action labels and verified each transition against the API. Broader candidate acceptance and the bilateral signature run remain pending. Next M09-core.

## M09-core · verified exact amounts

- Listing review, offer review and commercial comparisons now use one strict whole-kg and integer-paise multiplication. The comparison keeps requested quantity equal across alternatives and preserves unknown expenses as null. Explicit zero and negative seller proceeds remain supported.
- `PYTHONPATH=backend:. pytest -q tests/unit/test_buyer_allocation.py tests/integration/test_farmer.py tests/integration/test_supply_agreement_http.py`: 19 passed on the disposable PostgreSQL 16 database. Scoped Ruff passed. Tests include the money limit, rejection of overflow after expenses, zero versus missing and existing agreement stock and receipt boundaries.
- Elephant self-review checked the arithmetic remains in the domain and reviewed totals flow into immutable terms. Goldfish self-review exercised at-limit and limit+1 totals and strict quantity typing. Earnings surfaces and private quote comparison remain Wave 2 work. Next M10.
