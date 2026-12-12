# Verification Toolkit Handoff

## Branch and Baseline

- **Repository:** `https://github.com/mahesh-mettireddy/mandivoice`
- **Branch:** `test/verification-toolkit`
- **Baseline `main` SHA:** `64d387ed8b92116ce3fd2c3b07bd819183c66bf4`
- **Original Round 2 SHA:** `671cd4a123ef3f00619b7c7c76f0f1a387a3fd93`

## Fail-Closed Runner & Targeted Adversarial Mutation Suite

- `python verification/run_all.py`: Executes all 6 verification modules with bounded per-module timeouts (`--timeout`, default `120s`), parses actual `unittest` counts (`tests_run`, `failures`, `errors`, `skipped`), rejects `0`-test runs and skipped tests, detects stale `MODULE_STATUS.json` claims, and records `tested_revision` + `execution_scope` (`FULL_SUITE` vs `PARTIAL_MODULE`).
- `python -m verification.mutation_suite`: Runs 21 deterministic targeted mutants (16 V2 + 5 T03/T04/T05/T08/T09) against hardened verification boundaries across all modules, runner, integration contracts, and evidence reconciliation (`surviving_mutants` must be `0`). Tests toolkit boundaries only; NOT production code mutation coverage.
- `python -m unittest discover -s verification -p "test_runner_*.py" -v`: Executes runner failure modes (`RUN-01..04`), cross-module acceptance distinctions, and mutation detection assertions.

## Verified Integration Schemas for Future Codex / AntiGravity C1 Runs

Supply C1 outputs conforming to these verified adapter schemas (no application paths or routes are assumed by the toolkit):

### 1. Production Allocator Results (`verification/oracle/comparator.py`)
Invoke `compare_batch_payload(payload)` or `python -m verification.oracle.comparator <batch.json>`.
Top-level JSON object:
- `tested_revision` (optional str matching target commit SHA), `required_case_ids` (optional list of str)
- `cases` (non-empty list of unique `case_id` objects):
  - `lots`: list of `ExecutableLot` dicts (`lot_id`, `supplier_id`, `stock_kg` int >=1, `rate_paise_per_kg` int >=1, `version` int >=1, `unit="kg"`, `pack_type="DIVISIBLE_KG"`, `source_kind="PUBLISHED_LISTING"`)
  - `requested_kg` (strict int >=0), `budget_mode` (`"CAPPED"`|`"`UNLIMITED`"`|`"`UNKNOWN`"`), `budget_paise` (strict int >=0 or `null`), `split_mode` (`"MULTI_LOT"`|`"`SINGLE_LOT`"`|`"`UNDECIDED`"`)
  - `candidate_result`: `{case_id, executable (bool), status (non-empty normalized status; COMMITTED/CONFIRMED/AUTHORIZED rejected), allocated_kg (strict int >=0), total_cost_paise (strict int >=0), allocations ({lot_id: int_kg}), authorizes_commit: false}` plus optional C08 metadata (`requested_kg`, `shortfall_kg`, `physical_shortfall_kg`, `budget_shortfall_kg`, `unused_budget_paise`, `additional_budget_for_full_paise`, `additional_budget_completes_goal`, `considered_lot_ids`, `selected_versions`, `selected_suppliers`, `requires_split_confirmation`, `requires_partial_consent`, `bounded_subset`, `globally_optimal_claimed`, `may_proceed_to_review`)

### 2. Wishu Extraction Results (`verification/voice/evaluator.py`)
Invoke `evaluate_corpus_outputs(corpus, outputs, require_full_corpus=True)` or `python -m verification.voice.evaluator --outputs <outputs.json>`.
JSON array (non-empty, unique `(fixture_id, is_post_clarification)` against `corpus.json` IDs):
- `{fixture_id, intent (one of ALLOWED_INTENTS), extracted_fields (dict), numeric_roles (dict), patches ([{field, op, proposed_value, source_quote, occurrence?}]), ambiguity ({field, reason, ...} | null), applied_to_generation (positive int >=1 | null), emitted_mutations ([str]), is_post_clarification (bool), latency_ms (finite float >=0 | null)}`
- Output evaluator summary (`oracle` / `voice_eval` ingest schema): requires `{corpus_size >=1, evaluated_count >=1, first_pass, post_clarification, unsafe_mutation_cases >=0, native_speaker_verified (bool), native_reviewer_id (required if verified)}`

### 3. Commercial Challenge Observations (`verification/challenges/evaluator.py`)
Invoke `evaluate_challenge_results(scenarios, payload)` or `python -m verification.challenges.evaluator --results <results.json>`.
Top-level JSON object `{tested_revision?, results: [...]}` (non-empty, unique `scenario_id` in `scenarios.json`):
- Per entry: `{scenario_id, status ("PASS"|"FAIL"|"NOT_RUN"|"BLOCKED"), evidence (dict satisfying scenario-specific evidence_schema.required_fields types/bounds/exact predicates in scenarios.json), parameters? (strict types; no bool/string coercion), forbidden_outcomes_observed? (list), observed_procurement? (required for oracle-backed scenarios: executable, allocated_kg, total_cost_paise, shortfall_kg, unused_budget_paise, allocations, plus recovery fields when require_recovery_fields=true)}`

### 4. PostgreSQL 16 JUnit Results (`verification/reporting/ingest.py`)
Pass `--junit-xml <pg16_junit.xml>` to `verification.reporting.render`.
- Standard `<testsuite>` / `<testsuites>` XML (`<= 5,000,000` bytes; no `<!DOCTYPE>`/`<!ENTITY>`).
- Declared `tests`, `failures`, `errors`, `skipped` must be nonnegative strict integers reconciling exactly with `<testcase>` element counts and child `<failure>`/`<error>`/`<skipped>` tags.
- All-skipped suites evaluate as `NOT_RUN` (`all_skipped=true`), partial skips as `PARTIAL`, zero failures/skips/errors with `tests > 0` as `PASS`.

### 5. Browser Evidence (`verification/responsive/validator.py`)
Invoke `evaluate_browser_results(payload, base_dir=..., verify_files_exist=True)` or `python -m verification.responsive.validator --results <browser_results.json>`.
Top-level JSON object `{tested_revision?, browser_executed: true, results: [...], evidence_inventory?: [...]}`:
- `results`: unique `(check_id, viewport_id)` matching `checklist.json` and `viewports.json`, with `status ("PASS"|"FAIL"|"BLOCKED")` and scenario measurements (`horizontal_overflow_px`, `min_touch_target_px`, `voice_trigger_px`, `text_clipped`, `keyboard_focus_visible`, `escape_approves`, `account_switch_leaked`, `contrast_ratio` exact `>= 4.5`).
- `evidence_inventory`: `{check_id, viewport_id, path (relative inside base_dir, no .., no symlink escape), sha256 (64-hex lowercase)}`. File validation failures set `evidence_valid=false` without inflating `failed_checks > total_checks`.

### 6. Deployment & Provider Evidence (`verification/reporting/aggregator.py`)
Passed via `build_acceptance_report(..., deployment_verification=..., provider_feasibility=..., native_speaker_review=...)`:
- Each expects a structured dict containing `status` in `{"PASS", "FAIL", "NOT_RUN", "PARTIAL", "BLOCKED"}` and sanitized metadata (never include passwords, API keys, auth headers, bearer tokens, cookies, raw transcripts, or private buyer budgets; `aggregator.py` applies structured key redaction).

### 7. Acceptance Reporting Consolidation (`verification/reporting/render.py`)
Command:
`python -m verification.reporting.render --revision <git_sha> --branch test/verification-toolkit --toolkit-json <toolkit_run.json> [--oracle-json ...] [--voice-json ...] [--challenges-json ...] [--market-json ...] [--junit-xml ...] [--responsive-json ...] --out-dir verification/evidence`
Outputs `acceptance_evidence.json`, `acceptance_evidence.html` (HTML-escaped), and `acceptance_evidence.md` (table-cell sanitized), preserving `complete_toolkit_acceptance` vs `declared_scope_toolkit_status` vs `overall_c1_application_acceptance` fail-closed.

## Acceptance Obligations Matrix & Isolated C1 Integration Harness (Phase B0–B9)

- **Disposition & Obligations Registers:** `verification/DISPOSITION_REGISTER.json` (`44/44 CONFIRMED_FIXED`), `verification/acceptance/obligations.json` (`51` frozen C1 obligations across `G01–G11`, `B16`, `C03–C15`), validated by `python -m verification.acceptance.matrix`.
- **Integration & Concurrency Harness (`verification/integration/`, `verification/responsive/e2e_driver.py`):**
  - Exact missing live execution bindings across all 7 integration areas are documented in `verification/integration/README.md` (PG16 `COMP-01..20`/26 C05 tables + test seams, auth/canary/OpenAPI live HTTP pagination probe, C1 allocator oracle bridge, Wishu/provider fault seams, two-role Playwright `SelectorMap`, Compose/Dockerfile/PG16 restore & bounded local load).
  - Safe isolated target config (`TargetConfig` in `config.py`): rejects non-local targets without `MANDIVOICE_ALLOW_REMOTE_DISPOSABLE=true`, rejects SQLite/`:memory:`, requires `MANDIVOICE_DISPOSABLE_ENV=true` & `MANDIVOICE_ALLOW_MUTATIONS=true`, generates unique per-run `run_id` namespaces (`mvtest_*`), and restricts artifacts under `verification/evidence/runs/` with secret/canary redaction.
  - Per-user isolated C11 HTTP/CSRF/cookie/Idempotency-Key client (`api_client.py`), disposable PostgreSQL 16 barrier harness (`pg_harness.py`), COMP-01..COMP-20 concurrency/lock-order/rollback/golden assertions (`comp_assertions.py`, `c1_commercial_driver.py`), auth/canary/OpenAPI checks (`auth_api_suite.py`), commerce/oracle-bridge/market fallback checks (`commerce_market_suite.py`), Wishu/provider resilience (`wishu_provider_suite.py`), two-role Playwright E2E driver with un-guessed `SelectorMap` (`e2e_driver.py`), Compose/Dockerfile/PG16-restore/bounded-load checks (`ops_security_load_suite.py`), and owner live-deploy procedure (`verification/acceptance/DEPLOYMENT_CHECKLIST.md`).
- **Execution Commands:**
  - Standalone 6-module toolkit: `python verification/run_all.py` (or `--json`, `--with-mutations`)
  - Runner & targeted adversarial mutants: `python -m unittest discover -s verification -p "test_runner_*.py" -v`
  - Harness & contract assertion suites (positive + negative controls): `python -m unittest discover -s verification/integration -p "test_*.py" -v`
  - Obligations & acceptance negative controls: `python -m unittest discover -s verification/acceptance -p "test_*.py" -v`
  - Full fail-closed C1 acceptance run (exits `2` NOT_RUN when C1/PG16 absent): `python -m verification.acceptance.runner`
  - Live C1 + disposable PG16 env vars: `MANDIVOICE_TEST_BASE_URL`, `MANDIVOICE_TEST_PG_DSN` or `MANDIVOICE_TEST_PG_CONTAINER`, `MANDIVOICE_DISPOSABLE_ENV=true`, `MANDIVOICE_ALLOW_MUTATIONS=true`, `MANDIVOICE_EXPECTED_REVISION=<sha>`

## External Checks Still `NOT RUN`
- C1 live backend/PostgreSQL 16 execution (`COMP-01`..`COMP-20`, `DB-SCHEMA`, `AUTH-01`..`06`, `COMM-01`..`05`, `WISHU-01`..`03`, `OPS-01`..`03`)
- Production C1 allocator comparison (`production_allocator_comparison: NOT_RUN`)
- Native-speaker multilingual review (`native_speaker_review: NOT_RUN`)
- Google Cloud provider evaluation integrated with C1 (`provider_feasibility_testing: NOT_RUN`; standalone S0 feasibility reported completed prior to mission)
- Two-role C1 browser E2E evaluation across 21 checks × 5 viewports (`real_browser_verification: NOT_RUN`)
- Live deployment verification (`actual_deployment_verification: NOT_RUN`)
- Independent EGM and Independent AI Council reviews (`NOT RUN`)
