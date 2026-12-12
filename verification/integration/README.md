# MandiVoice Integration & C1 Live Execution Bindings

All test adapters, invariant assertions, and safety controls in `verification/integration/` and `verification/responsive/e2e_driver.py` are implemented without inventing C1 backend routes, Pydantic field names, SQLAlchemy models, or React DOM selectors.

When Codex publishes the C1 implementation, supply the missing live bindings below before executing `python -m verification.acceptance.runner` against a disposable target.

## Required Target Prerequisites (All Suites)
- `MANDIVOICE_TEST_BASE_URL=http://127.0.0.1:<port>` (non-local targets rejected unless `MANDIVOICE_ALLOW_REMOTE_DISPOSABLE=true`)
- `MANDIVOICE_DISPOSABLE_ENV=true`
- `MANDIVOICE_ALLOW_MUTATIONS=true`
- `MANDIVOICE_EXPECTED_REVISION=<exact_git_sha>` (verified via `/api/v1/health/live`)
- `MANDIVOICE_TEST_PG_DSN` or `MANDIVOICE_TEST_PG_CONTAINER` pointing to PostgreSQL 16 (SQLite/`:memory:` rejected)

## Exact Missing Live Bindings by Suite

### 1. Commercial Concurrency & PG16 Schema (`c1_commercial_driver.py` / `COMP-01`..`COMP-20`, `DB-SCHEMA`)
- **Currently Operational on PG16 + C1:** `verify_prerequisites()` and `check_c05_schema_constraints()` (all 26 C05 tables including `commodity_aliases`, `alembic_version`, 0 `CASCADE` FKs, CHECK bounds, indexes, `partial_consents` unique index).
- **Missing Bindings (`case_runners` map):**
  - Concrete C11 POST/PATCH JSON request bodies for `/api/v1/auth/register`, `/seller/drafts`, `/seller/drafts/{id}/publication-review`, `/buyer/goals`, `/buyer/goals/{id}/partial-consent-review`, `/buyer/goals/{id}/offer-review`, `/offers/{id}/counter-review`, `/offers/{id}/approval-review`, and `/proposals/{id}/decision`.
  - Controlled test-only C1 seams required for deterministic failure/timing scenarios:
    - `COMP-08`: DB clock / lock-wait expiry seam confirming `clock_timestamp()` check occurs AFTER acquiring parent locks.
    - `COMP-11`: Simulated lost HTTP response after `PENDING_OTHER_PARTY` first approval before counterparty commits.
    - `COMP-14`: Safe test-only persistence failure injection during second-approval/stock/agreement/event commit.
    - `COMP-15`: Controlled app process restart hook in disposable Compose/local runner.
    - `COMP-16`: Controlled in-flight Wishu turn slow/cancel seam for generation CAS.

### 2. Identity, RBAC, Private Canary & API Contract (`auth_api_suite.py` / `OBL_AUTH_01`..`06`)
- **Currently Operational on Live C1:** `/openapi.json` C11 route audit (`assert_c11_openapi_routes`) and live HTTP over-limit pagination probe (`pagination_probe_path`).
- **Missing Bindings:**
  - Confirmed seeded locality IDs (`GET /api/v1/localities?pin=...`) for multi-user registration (`BUYER`, `SELLER`, `ADMIN` deny check).
  - Authenticated multi-user session workflow creating a buyer goal containing a synthetic private budget canary and sweeping `demands`, `marketplace/listings`, `offers`, `errors`, `activity`, `admin/stats`, and optional sanitized log/trace exports.

### 3. Farmer/Buyer Utility, Production Oracle & Market (`commerce_market_suite.py` / `OBL_COMM_01`..`05`)
- **Currently Operational:** `assert_c1_allocator_bridge()` connecting batch responses directly to Module 1 `compare_batch_payload()`, and `assert_market_application_contract()` connecting to Module 4 `evaluate_comparable_evidence()`.
- **Missing Bindings:** Live HTTP extraction adapter mapping C1 `/api/v1/buyer/goals/{id}/plan` JSON responses into `ProductionAllocationResult` batch inputs, plus test-seam fault injection on C1's `MarketDataPort` for deterministic upstream timeout/empty-response checks without live government API calls.

### 4. Wishu & Provider Resilience (`wishu_provider_suite.py` / `OBL_WISHU_01`..`03`)
- **Missing Bindings:** Live C1 `/api/v1/wishu/turn` multipart/JSON harness + test-only fault-injection seam on `LanguageModelPort`, `SpeechToTextPort`, and `TextToSpeechPort` (testing `TIMEOUT`/`RATE_LIMIT`/`UNAVAILABLE`/`INVALID_SCHEMA`/`REFUSAL`, 2-attempt cap, TTS failure canonical fallback, and `/health/ready` independence without paid provider requests).

### 5. Two-Role Browser E2E & A11y (`verification/responsive/e2e_driver.py` / `OBL_E2E_01`..`03`)
- **Missing Bindings:**
  - Verified C1 React `SelectorMap` containing all 10 required keys (`register_form`, `seller_listing_review`, `buyer_goal_form`, `recovery_card`, `partial_consent_dialog`, `offer_inbox`, `approval_button`, `reject_button`, `receipt_panel`, `logout_button`) derived from actual C1 UI/test IDs.
  - Playwright step bindings driving seller + buyer isolated browser contexts across registration -> listing -> goal/recovery/consent -> offline inbox/counteroffer -> dual approval -> bilingual receipt -> fallback states -> all 21 × 5 viewport/screenshot checks.

### 6. Operations, Backup/Restore & Bounded Local Load (`ops_security_load_suite.py` / `OBL_OPS_01`..`03`)
- **Currently Operational:** Read-only `audit_deployment_and_docker_contracts(repo_root)` when `--c1-repo-root` points to a C1 checkout, and `run_bounded_local_load(...)` percentile aggregator.
- **Missing Bindings:** Disposable PG16 `pg_dump` / `pg_restore` + `alembic upgrade head` shell wrapper bound to the disposable DB container/DSN, and live C1 workflow callable bound into `run_bounded_local_load` (capped `<=16` workers, `<=200` requests).
