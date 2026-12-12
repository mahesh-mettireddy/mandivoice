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

## External Checks Still `NOT RUN`
- Production C1 allocator comparison
- Native-speaker multilingual review
- Google Cloud provider evaluation
- PostgreSQL 16 concurrency integration tests
- C1 browser E2E evaluation
- Live deployment verification
- Independent EGM and Independent AI Council reviews
