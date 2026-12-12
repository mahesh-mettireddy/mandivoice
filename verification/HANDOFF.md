# Verification Toolkit Handoff

## Branch and Baseline

- **Branch:** `test/verification-toolkit`
- **Baseline `main` SHA:** `64d387ed8b92116ce3fd2c3b07bd819183c66bf4`
- **Original Round 2 SHA:** `671cd4a123ef3f00619b7c7c76f0f1a387a3fd93`

## Completed Modules

### Module 1 — Independent Procurement Reference Oracle (`verification/oracle/`)
- **Governing Clauses / Gate:** C03, C08, C15, Gate 05.
- **Capabilities:**
  - Strict integer paise / whole-kg validation (`models.py`), enforcing `MAX_QTY_KG=1_000_000`, `MAX_RATE_PAISE=1_000_000`, `MAX_MONEY_PAISE=1_000_000_000_000`, and `Decimal` input conversion.
  - Separate 3-bucket eligibility classifier (`eligibility.py`) enforcing `COMPATIBLE` / `UNKNOWN` / `EXCLUDED`, quote/market isolation, supplier allowlist/exclusion, fixed-pack rejection, and `max_candidates` bounding.
  - Independent bounded exhaustive reference solver (`solver.py`) for `MULTI_LOT`, `SINGLE_LOT`, and `UNDECIDED` split modes and `CAPPED` / `UNLIMITED` / `UNKNOWN` budget modes, plus isolated `plan_quotes`.
  - Pure read-only recovery preview (`recovery.py`) distinguishing physical supply vs budget shortfalls without silent constraint relaxation.
  - Mandatory frozen Golden Fixtures A–D (`fixtures.py`), 1,200 seeded randomized cases + brute-force cross-check + mutation tests (`randomized.py`), and JSON batch comparator (`comparator.py`).
- **Command:** `python verification/run_all.py --module oracle`
- **Codex Adapter Boundary:** Serialize C1 allocator inputs/outputs to the JSON schema in `verification/oracle/README.md` and run `python -m verification.oracle.comparator <batch.json>` or call `verification.oracle.compare_allocation_result(...)`.

### Module 2 — Multilingual Extraction Verification (`verification/voice/`)
- **Governing Clauses / Gate:** C09, B16, C15, Gate 02.
- **Capabilities:**
  - 42 synthetic multilingual transcript fixtures (`corpus.json`) across `en`, `hi`, `te`, `mixed`, covering all 5 frozen idioms, rice vs. paddy, bags/crates, fixed packs, negation, supplier exclusions, contextual edits, cancellation, stale generation protection, and unsupported auto-authorization requests.
  - Strict schema validator (`schema.py`), NFC boundary source-quote & numeric-role evaluator (`evaluator.py`), and fluent-speaker review checklist (`REVIEW_CHECKLIST.md`).
- **Command:** `python verification/run_all.py --module voice`
- **Codex Adapter Boundary:** Export Wishu `ExtractionOutput` records to JSON and evaluate via `python -m verification.voice.evaluator --outputs <outputs.json>`.

### Module 3 — Off-Script Mentor Challenge Suite (`verification/challenges/`)
- **Governing Clauses / Gates:** C03, C06–C13, C15, Gates G01–G11.
- **Capabilities:**
  - 26 parameterized mentor challenge scenarios (`scenarios.json`) covering all 11 gates, dynamically backed by Module 1's procurement oracle and referencing Module 2's multilingual corpus.
  - Strict scenario & parameter validator (`schema.py`), challenge card generator and C1 live-result validator (`evaluator.py`), and `MENTOR_GUIDE.md`.
- **Command:** `python verification/run_all.py --module challenges`
- **Codex Adapter Boundary:** Export live C1 scenario execution logs/results to JSON and validate via `python -m verification.challenges.evaluator --results <results.json>`.

### Module 4 — Market-Data Integrity Checker (`verification/market/`)
- **Governing Clause / Gate:** C08, Gate 03.
- **Capabilities:**
  - Read-only snapshot & manifest loader (`reader.py`), verifying SHA-256 and declared row counts.
  - Strict schema, provenance, freshness (`<=3d` recent, `<=30d` historical, `>30d` stale), exact `Decimal` unit conversion, duplicate detection, anomaly reporting, and C08 comparable-evidence aggregation (`validator.py`).
  - Audited `data/snapshots/mandi-2026-11-29.jsonl.gz` (5,704 rows): SHA-256 & row count verified, 0 duplicates, 4 upstream `0.01` INR/quintal Patti APMC anomalies flagged.
- **Command:** `python verification/run_all.py --module market`

### Module 5 — Acceptance Evidence & Reporting (`verification/reporting/`)
- **Governing Clauses / Gates:** B16, C15, Gates G01–G11.
- **Capabilities:**
  - Strict JUnit XML and verification JSON ingestion (`ingest.py`).
  - Evidence aggregator (`aggregator.py`) enforcing separation of `BUILT`/`PARTIAL`/`PLANNED`/`BLOCKED` vs `PASS`/`FAIL`/`NOT_RUN`, 7 distinct execution domains, nearest-rank latency percentiles without median inference, and secret/PII redaction.
  - Deterministic JSON, HTML-escaped HTML, and Markdown report renderer (`render.py`).
- **Command:** `python verification/run_all.py --module reporting`

### Module 6 — Responsive UI & Accessibility Verification (`verification/responsive/`)
- **Governing Clauses / Gate:** B12, C12, C13, C15, Stitch UI/UX, Gate 10.
- **Capabilities:**
  - Five viewport parameters (`360x800`, `390x844`, `768x1024`, `1024x768`, `1440x900`) explicitly scoped as test parameters (`viewports.json`).
  - 21 structured UI & accessibility checks (`checklist.json`), Stitch WCAG 2.1 AA palette contrast verifier, browser execution & screenshot inventory validator (`validator.py`), and optional read-only smoke runner (`smoke_runner.py`).
- **Command:** `python verification/run_all.py --module responsive`
- **Codex Adapter Boundary:** Produce C1 Playwright results JSON matching `verification/responsive/README.md` and validate via `python -m verification.responsive.validator --results <browser_results.json>`.

## External Checks Still `NOT RUN`
- Production C1 allocator comparison
- Native-speaker multilingual review
- Google Cloud provider evaluation
- PostgreSQL 16 concurrency integration tests
- C1 browser E2E evaluation
- Live deployment verification
- Independent EGM and Independent AI Council reviews
