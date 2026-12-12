# MandiVoice Integration & C1 Live Execution Bindings (Final Freeze R2)

All test adapters, invariant assertions, and safety controls in `verification/integration/` and `verification/responsive/e2e_driver.py` are implemented without inventing C1 backend routes, Pydantic field names, SQLAlchemy models, or React DOM selectors.

When Codex publishes the C1 implementation through Wave 1 and Wave 2, supply the missing live bindings below before executing `python -m verification.acceptance.runner` against a disposable target.

## Required Target Prerequisites (All Live Suites)
- `MANDIVOICE_TEST_BASE_URL=http://127.0.0.1:<port>` (or `http://localhost:<port>` — single-origin FastAPI serving built React/Vite assets in local demo mode; non-local targets rejected unless `MANDIVOICE_ALLOW_REMOTE_DISPOSABLE=true`)
- `MANDIVOICE_DISPOSABLE_ENV=true`
- `MANDIVOICE_ALLOW_MUTATIONS=true`
- `MANDIVOICE_EXPECTED_REVISION=<exact_git_sha>` (verified via `/api/v1/health/live`)
- `MANDIVOICE_TEST_PG_DSN` or `MANDIVOICE_TEST_PG_CONTAINER` pointing to real PostgreSQL 16 (SQLite/`:memory:` rejected)

## Exact Missing Live Bindings by Suite

### 1. Commercial Concurrency & PG16 Schema (`c1_commercial_driver.py` / `COMP-01`..`COMP-20`, `DB-SCHEMA`)
- **Currently Operational on PG16 + C1:** `verify_prerequisites()` and semantic `check_c05_schema_constraints()` (`validate_c05_pg_catalog` over 26 C05 tables including `commodity_aliases`, uuid/bigint/date/timestamptz types, semantic CHECK constraints, non-CASCADE FKs, unique scopes, `partial_consents` partial unique index predicate, single `alembic_version` head).
- **Missing Bindings (`case_runners` map):**
  - Concrete C11 POST/PATCH request bodies for `/api/v1/auth/register`, `/seller/drafts`, `/seller/drafts/{id}/publication-review`, `/buyer/goals`, `/buyer/goals/{id}/partial-consent-review`, `/buyer/goals/{id}/offer-review`, `/offers/{id}/counter-review`, `/offers/{id}/approval-review`, and `/proposals/{id}/decision` (including `COMP-13` R2 human + evidence-backed voice authorization & negative model/shortcut calls).
  - Controlled test-only C1 seams required for deterministic failure/timing scenarios: `COMP-08` lock-wait DB clock expiry, `COMP-11` simulated lost HTTP response after `PENDING_OTHER_PARTY`, `COMP-14` second-approval persistence fault, `COMP-15` disposable app restart hook, and `COMP-16` in-flight Wishu turn slow/cancel seam.

### 2. Identity, Loopback Cookie Security, RBAC, Private Canary & API Contract (`auth_api_suite.py` / `OBL_AUTH_01`..`06`)
- **Currently Operational on Live C1:** `/openapi.json` C11 route prefix audit and live HTTP over-limit pagination probe (`limit > 100` validating `{items, next_cursor}`).
- **Missing Bindings:** Seeded locality IDs for `BUYER`/`SELLER` registration, authenticated multi-user session workflow for private canary sweep, and live startup/HTTP harness probing `LOCAL_LOOPBACK_HTTP` cookie `Secure` flag vs `localhost`/`127.0.0.1` Origin mismatch and hostile `Host`/`Origin` headers (`assert_cookie_origin_and_loopback_policy`).

### 3. Farmer/Buyer Utility, Production Oracle & Market (`commerce_market_suite.py` / `OBL_COMM_01`..`05`)
- **Currently Operational:** `assert_c1_allocator_bridge()` to Module 1 oracle (`compare_batch_payload`), `assert_quotes_clone_and_demand_contracts()`, `assert_market_application_contract()` to Module 4 (`evaluate_comparable_evidence`), and `audit_multi_commodity_snapshot_coverage()`.
- **Missing Bindings:** Live HTTP extraction adapter mapping C1 `/api/v1/buyer/goals/{id}/plan` & `/market/references` JSON payloads into the assertion suite, plus test-seam fault injection on C1's `MarketDataPort` for deterministic upstream timeout/empty-response checks without live government API requests.

### 4. Wishu & Google-Only Provider Resilience (`wishu_provider_suite.py` / `OBL_WISHU_01`..`03`, `P02`)
- **Missing Bindings:** Live C1 `/api/v1/wishu/turn` multipart/JSON harness + test-only fault-injection seam on Google Gemini, STT, and TTS adapters verifying capability pinning (`model_id`, `region`, `sdk_name`, `structured_output_verified`, `thinking_supported`), 2-attempt cap, zero Wispr/Bedrock adapters, and `/health/ready` independence without unauthorized paid calls.

### 5. Persistent History & Evidence-Backed Voice Authorization (`history_voice_suite.py` / `H01`–`H04`, `V01`–`V07`)
- **Missing Bindings:**
  - Live HTTP + PG16 session adapters calling `/api/v1/wishu/history`, `DELETE /api/v1/wishu/history/{turn_id}`, `POST /api/v1/proposals/{id}/voice-challenge`, `POST /api/v1/proposals/{id}/voice-decision`, and `GET /api/v1/wishu/turns/{id}/authorization-evidence`.
  - Test-only fault-injection seam simulating evidence persistence failure (`V05`) and DB/transport lost response (`V06`), plus controlled Chromium MediaRecorder MIME/codec fixtures (`<=10s / 1 MiB` confirmation bounds).

### 6. Two-Role Browser E2E, UX & Accessibility (`verification/responsive/e2e_driver.py` / `OBL_E2E_01`..`03`, `U01`–`U05`)
- **Missing Bindings:**
  - Verified C1 React `SelectorMap` containing all 10 required keys (`register_form`, `seller_listing_review`, `buyer_goal_form`, `recovery_card`, `partial_consent_dialog`, `offer_inbox`, `approval_button`, `reject_button`, `receipt_panel`, `logout_button`) plus selectors for `My Plan`, `Orders`, `My History`, `ReviewDialog`, and voice composer controls (`U01`–`U05`).
  - Playwright step bindings across two independent tiled browser profiles (Seller + Buyer), verifying `360/390/768/1024/1440` widths, `200%` zoom, Telugu/Hindi typography, mic denial, TTS stop before capture, zero `FixtureBar`, and root-confined SHA-256 screenshots.

### 7. Operations, Google-Only Scan, Outage Resilience & Chosen-Target Deploy (`ops_security_load_suite.py` / `OBL_OPS_01`..`03`, `P01`, `P03`)
- **Currently Operational:** `audit_deployment_and_docker_contracts(repo_root)`, `assert_p01_google_only_dependencies()`, `assert_p03_core_resilience_under_ai_and_network_outage()`, `assert_local_same_origin_demo_deployment()`, and `run_bounded_local_load()`.
- **Missing Bindings:** `--c1-repo-root` active checkout for static dependency/config scanning (`P01`), disposable PG16 `pg_dump` / `pg_restore` + `alembic upgrade head` script (`OBL_OPS_02`), network/AI fault-injection harness (`P03`), and live C1 workflow callable (`OBL_OPS_03`, capped `<=16` workers, `<=200` requests).

### 8. C1 Domain Unit Adapters & Manual Procedures (10 Obligations outside Automated Suite Runners)
- **5 C1 Domain Unit Obligations (`C1_UNIT_*`):** Supply execution JSON adapters verifying C1's own boundary money/Decimal/allocator/voice/market unit suites (`C1_UNIT_MONEY_BOUNDS`, `C1_UNIT_DECIMAL_CONVERSION`, `C1_ORACLE_BATCH`, `C1_VOICE_CORPUS_EVAL`, `C1_MARKET_INTEGRATION`).
- **4 Manual Procedures (`verification/acceptance/MANUAL_PROCEDURES.md`):** Signed fluent native-speaker review (`OBL_MANUAL_NATIVE_SPEAKER_REVIEW`), authorized GCP preflight provenance (`OBL_MANUAL_GCP_PREFLIGHT`), chosen-target deploy evidence (`OBL_MANUAL_LIVE_DEPLOY` with explicit `selected_target` and `cloud_deployment_status`), and isolated fresh-context EGM/AI Council (`OBL_MANUAL_INDEPENDENT_EGM_AND_COUNCIL`).
