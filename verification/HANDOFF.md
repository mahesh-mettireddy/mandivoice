# Verification Toolkit Handoff — Final Freeze R2

## Branch, Freeze Provenance, and Baseline

- **Repository:** `https://github.com/mahesh-mettireddy/mandivoice`
- **Final Alignment Branch:** `test/v1-final-alignment` (branched from `test/verification-toolkit` at `ab28875c0a66a6f1e6b450fabf6cea88f3992e8b`)
- **Baseline `main` SHA (unchanged):** `64d387ed8b92116ce3fd2c3b07bd819183c66bf4`
- **Original Round 2 SHA:** `671cd4a123ef3f00619b7c7c76f0f1a387a3fd93`
- **Authoritative Docs Bundle:** `MandiVoice_V1_Final_Frozen.zip` (`V1.0 Final Freeze R2 | 2026-12-12`, SHA-256 `cd6a22ff5406a505cd6cd1b90ceae18fa3830a44c48339ff329d9d78b3bcf4ab`, manifest verified)

## Fail-Closed Runner & Targeted Adversarial Mutation Suite

- `python verification/run_all.py`: Executes all 6 verification modules with bounded per-module timeouts (`--timeout`, default `120s`), parses actual `unittest` counts (`tests_run`, `failures`, `errors`, `skipped`), rejects `0`-test runs and skipped tests, detects stale `MODULE_STATUS.json` claims, and records `verification_revision` & `execution_scope` (`FULL_SUITE` vs `PARTIAL_MODULE`).
- `python -m verification.mutation_suite`: Runs deterministic targeted adversarial mutants (`16` V2 + `5` T03–T09 + `14` T18 = `35` mutants total) against hardened verification toolkit boundaries (`surviving_mutants` must be `0`).
  > **Boundary Note:** Targeted toolkit mutants test verification boundary rejection against synthetic/forged payloads; they are **not** production-code mutation testing coverage.
- `python -m unittest discover -s verification -p "test_runner_*.py" -v`: Executes runner failure modes (`RUN-01..04`), cross-module acceptance distinctions, and mutation detection assertions.

## Dependency-Ordered Delivery & Validation Plan (07_Sequential_Module_Delivery_and_Git_Gates)

Codex executes sequentially as a single agent across two dependency-ordered waves:

### Wave 1 (Core Vertical Path -> Signature Integration Gate)
`S0 -> M01 -> M02 -> M03 -> M04 -> M05 -> M07 -> M09-core -> M10 -> M11 -> M12-core -> Signature Integration Gate`

1. **S0 (Status Only, No Product Mutation):** Reconcile current repo/schema (`26` logical tables target vs physical schema), migration graph, provider entitlements, and toolkit alignment without silent rewrites.
2. **M01 (Identity, Locality, Security):** Local loopback/cookie origin checks (`assert_cookie_origin_and_loopback_policy`), registration/RBAC/CSRF/revocation (`test_auth_privacy_api.py`).
3. **M02 (Google Voice Adapter & MediaRecorder):** Google-only STT/TTS, `<=30s/5MiB` ordinary & `<=10s/1MiB` confirmation BYTEA, MediaRecorder codec negotiation, `test_v07_...` (`test_history_and_voice_auth.py`). *(Voice execution remains blocked until M10/M11 land.)*
4. **M03 (Wishu Harness, History & Reversible Grounding):** Persistent turn history across restart/logout (`assert_h01`..`assert_h04`), R2 reversible deterministic grounding & negation/preview safety (`verify_source_quote_r2`, `test_voice.py`, `test_wishu_and_providers.py`).
5. **M04 (AGMARKNET Market & Locality):** `python -m unittest discover -s verification/market -p "test_*.py" -v`, multi-commodity/state snapshot coverage & timeout fallback (`test_commerce_and_market.py`).
6. **M05 (Supply Drafts & Listings):** Pure draft/listing stock validation (`test_commerce_and_market.py`). **Prerequisite:** End-to-end M05 publication **cannot** mark integrated until M10 authorization (`review -> decision -> atomic publish`) is wired!
7. **M07 (Buyer Goals & Procurement Oracle):** `python -m unittest discover -s verification/oracle -p "test_*.py" -v` + C1 allocator bridge (`assert_c1_allocator_bridge`). *(Agreement-ledger tests wait for M11.)*
8. **M09-core (Arithmetic):** Gross/net proceeds, buyer additional expenses, offer comparison (`assert_comm01`..`assert_comm03`).
9. **M10 (Human Authorization, Challenge & Evidence Binding):** Manual + consented evidence-backed voice decisions (`assert_comp_13_r2_human_and_voice_authorization`, `assert_v01`..`assert_v06`). Wire M05 publication review first; M06 attaches in Wave 2.
10. **M11 (Agreements & Real PG16 Locks):** C05 26-table semantic PG16 catalog validation (`validate_c05_pg_catalog`) + `COMP-01`..`COMP-20` barrier races (`test_comp_races_and_locks.py`).
11. **M12-core (Inbox, Orders, My History, Reconciliation):** `Orders` committed-only projection (`U03`), `My History` filters/privacy (`U04`), action-key reconciliation (`COMP-11`).
12. **Signature Integration Milestone (Wave 1 Gate):** Run end-to-end seller publish -> buyer `My Plan`/recovery -> `partial consent` -> offer/counter -> dual independent human/voice approvals -> committed receipt/`Orders`/`My History` across two isolated browser profiles on real PG16.

### Wave 2 (Supporting Scope -> Final 70-Obligation Release Gate)
`M06 -> M08 -> M09-remaining -> M12-remaining -> Final Integrated Release`

1. **M06 (Public Demands & Seller Opportunities):** Demand privacy / canary checks (`assert_quotes_clone_and_demand_contracts`, M10 authorization wired).
2. **M08 (Private Quote Batches):** `QuoteId` subset isolation & non-executability (`assert_quotes_clone_and_demand_contracts`).
3. **M09-remaining & M12-remaining:** Remaining channel comparison views, admin aggregate telemetry (`admin_stats` without private caps/transcripts), `U01`–`U05` responsive/a11y checks (`test_responsive.py`, `test_browser_e2e.py`), Google-only dependency scan (`P01`) & AI/network outage fault injection (`P03`), backup/restore & bounded local load (`test_ops_resilience_load.py`).
4. **Final 70-Obligation Release Gate:** Run `python -m verification.acceptance.runner` against chosen target (`LOCAL_PG16_SAME_ORIGIN` primary laptop demo or authorized `CLOUD_RUN_CLOUD_SQL` with explicit separate `cloud_deployment_status`) plus all live C1/PG16/browser/provider bindings documented in `verification/integration/README.md`.

## Module-by-Module Targeted Verification Commands

- **Standalone Toolkit & Mutants:** `python verification/run_all.py --with-mutations` / `python -m verification.mutation_suite`
- **M01 / AUTH / Loopback Cookies (`G01`, `G06`, `G11`):** `python -m unittest discover -s verification/integration -p "test_auth_privacy_api.py" -v`
- **M02 / M03 / M10 History & Voice Auth (`H01–H04`, `V01–V07`):** `python -m unittest discover -s verification/integration -p "test_history_and_voice_auth.py" -v`
- **M03 Extraction & R2 Reversible Grounding (`G02`):** `python -m unittest discover -s verification/voice -p "test_*.py" -v` and `test_wishu_and_providers.py`
- **M04 Market Integrity (`G03`):** `python -m unittest discover -s verification/market -p "test_*.py" -v`
- **M05–M09 Commerce & Oracle (`G04–G06`):** `python -m unittest discover -s verification/oracle -p "test_*.py" -v` and `test_commerce_and_market.py`
- **M10–M11 Concurrency, C05 PG16 Schema & R2 Auth (`G07–G08`, `COMP-01..20`):** `python -m unittest discover -s verification/integration -p "test_comp_races_and_locks.py" -v`
- **Challenges (`G01–G11`, 30 Scenarios):** `python -m unittest discover -s verification/challenges -p "test_*.py" -v`
- **Frontend UX & Browser E2E (`U01–U05`, `G10`):** `python -m unittest discover -s verification/responsive -p "test_*.py" -v` and `test_browser_e2e.py`
- **Google-Only Ops, Outage, Loopback Target & Load (`P01–P03`, `G09`, `G11`):** `python -m unittest discover -s verification/integration -p "test_ops_resilience_load.py" -v`
- **70-Obligation Acceptance Matrix & Runner:** `python -m verification.acceptance.matrix` / `python -m unittest discover -s verification/acceptance -p "test_*.py" -v` / `python -m verification.acceptance.runner`

## External Checks Still `NOT RUN`
- C1 live backend/PostgreSQL 16 execution (`COMP-01`..`COMP-20`, `DB-SCHEMA`, `OBL_AUTH_01`..`06`, `OBL_COMM_01`..`05`, `OBL_WISHU_01`..`03`, `H01`..`H04`, `V01`..`V07`, `OBL_OPS_01`..`03`, `P01`..`P03`, plus `C1_UNIT_*` live adapters)
- Production C1 allocator batch comparison (`production_allocator_comparison: NOT_RUN`)
- Native-speaker multilingual & voice phrase review (`native_speaker_review: NOT_RUN`)
- Live Google Cloud provider capability & latency preflight on C1 (`provider_feasibility_testing: NOT_RUN`)
- Two-role C1 Chromium Playwright execution (`U01`..`U05`, 21 × 5 responsive checks: `NOT_RUN`)
- Owner chosen-target deployment verification (`OBL_MANUAL_LIVE_DEPLOY: NOT_RUN`; undeployed Cloud Run/SQL must stay `NOT_RUN`)
- Independent fresh-context EGM and Independent AI Council reviews (`NOT_RUN`)
