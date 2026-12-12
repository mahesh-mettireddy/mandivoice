# MandiVoice Verification Contract Map

Authoritative baseline:
- Repository `main` baseline SHA: `64d387ed8b92116ce3fd2c3b07bd819183c66bf4`
- Original Round 2 baseline SHA: `671cd4a123ef3f00619b7c7c76f0f1a387a3fd93`
- Frozen master specification: Revision C1 (11 December 2026), Part A (product scope & Gates 01–11), Part B (`B16`–`B18`), Part C (`C00`–`C19`).

## Clause-to-Module Mapping

| Clause / Gate | Summary Requirement | Verification Module |
|---|---|---|
| `C03` | Integer paise, whole-kg executable quantities, strict bool/float/negative/bounds validation, `MAX_QTY_KG=1_000_000`, `MAX_RATE_PAISE=1_000_000`, `MAX_MONEY_PAISE=1_000_000_000_000`, `Decimal` unit conversion, no fixed-pack optimizer | Module 1 (`verification/oracle/`) |
| `C08` (Procurement) | Exhaustive vs deterministic `(max_qty, min_cost, min_lots, canonical tie-break)`, budget modes (`CAPPED`, `UNLIMITED`, `UNKNOWN`), `allow_multiple` true/false/undecided, 3-bucket eligibility (`COMPATIBLE`, `UNKNOWN`, `EXCLUDED`), quote/market isolation, non-mutating recovery previews, golden Fixtures A–D, candidate bound (`<=500`) | Module 1 (`verification/oracle/`) |
| `G05` | Procurement oracle acceptance gate: arbitrary eligible whole-kg lot sets, single/multi-lot, zero/unknown/unlimited budget, cap+1, unknown compatibility, supplier allowlist/exclusion, fixed-pack limits, golden outputs | Module 1 (`verification/oracle/`) |
| `C09`, `B16`, `G02` | Multilingual extraction verification (~40 utterances across en/hi/te/code-mixed, Indian idioms, NFC `source_quote`, role binding, negation, ambiguity, unsafe mutation rejection) | Module 2 (`verification/voice/`) — VERIFIED |
| `C06`, `C07`, `C11`, `C13`, `G01`–`G11` | Parameterized off-script mentor commercial challenges, bilateral approval semantics, idempotency, lock/race scenarios, private canary isolation | Module 3 (`verification/challenges/`) — VERIFIED |
| `C08` (Market), `G03` | Genuine AGMARKNET snapshot provenance, freshness (<=3d recent, <=30d historical, >=3 observations), exact Decimal unit checks, no invented premiums | Module 4 (`verification/market/`) — VERIFIED |
| `B16`, `C15`, `G01`–`G11` | Consolidated evidence reporting (JUnit/JSON ingestion, BUILT/PARTIAL/PLANNED/BLOCKED vs PASS/FAIL/NOT RUN, HTML escaping, redacted summaries) | Module 5 (`verification/reporting/`) — VERIFIED |
| `C12`, `C13`, `C15`, `G10`, Stitch UI/UX | Responsive desktop/mobile UI & accessibility verification checklists, viewport config, WCAG contrast, result ingestion | Module 6 (`verification/responsive/`) — VERIFIED |
| `OR-01..06`, `VO-01..08`, `CH-01..05`, `MK-01..06`, `EV-01..06`, `UI-01..09`, `RUN-01..04`, `T01..T10` | V2 Adversarial Hardening 44-item Disposition Register (`CONFIRMED_FIXED`) + T01–T10 frozen C1 contract tuning (separate toolkit/app revisions, obligation scopes, strict pagination/origin/target identity, QuoteId isolation, C09 union, market provenance, semantic PG16 catalog checks, structured observed evidence) | `verification/DISPOSITION_REGISTER.json`, `verification/mutation_suite.py`, `verification/acceptance/`, & `verification/integration/` |
| `Part A G01–G11`, `B16`, `C03–C15` | Full Acceptance Obligations Traceability Matrix across Unit (`VERIFICATION_INFRASTRUCTURE_ONLY` vs C1 domain unit adapters), Contract/API, PostgreSQL 16 (`COMP-01`..`20` & semantic C05 catalog), Browser E2E, Ops/Security/Load, and Manual/External procedures | `verification/acceptance/obligations.json` & `verification/acceptance/matrix.py` |
