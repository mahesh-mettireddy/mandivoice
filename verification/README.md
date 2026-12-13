# MandiVoice Independent Verification Toolkit

Independent, fail-closed deterministic verification suite for MandiVoice **V1.0 Final Freeze R2**, residing exclusively under `verification/` on branch `test/v1-final-alignment`.

## Scope and Ownership

- **Toolkit owner:** Independent Verification Engineering Mission (`verification/` only).
- **Application owner:** Codex Cloud (12 logical modules in dependency-ordered Wave 1 & Wave 2, 26 logical PG16 tables, Google-only adapters, React+Vite UI, and final integration).
- **Runtime dependencies:** Python 3.11+ standard library only (`unittest`, `argparse`, `json`, `pathlib`, `decimal`, `itertools`, `xml.etree.ElementTree`, `html`). Zero web frameworks, cloud SDKs, database drivers, or paid AI/speech SDKs.

## Modules

| Module | Directory | Priority | Primary Gates | Governing Clauses | Status |
|---|---|---|---|---|---|
| 1. Independent Procurement Reference Oracle | `verification/oracle/` | P0 | G05 | C03, C08, C15 | VERIFIED |
| 2. Multilingual Extraction & R2 Grounding | `verification/voice/` | P0 | G02 | D03, B16, C09, C15 | VERIFIED |
| 3. Off-Script Mentor Challenge Suite (30 Scenarios) | `verification/challenges/` | P0 | G01–G11 | D01–D08, C03–C15 | VERIFIED |
| 4. Market-Data Integrity & Broad Coverage Checker | `verification/market/` | P1 | G03 | C08 | VERIFIED |
| 5. Acceptance Evidence & Reporting | `verification/reporting/` | P1 | G01–G11 | B16, C15 | VERIFIED |
| 6. Responsive UI, UX (`U01`–`U05`) & A11y Verification | `verification/responsive/` | P1/P2 | G10 | D06, C12, C13, C15.1, UI/UX | VERIFIED |
| 7. C1 Harness, History/Voice Auth (`H01–H04`, `V01–V07`), Google-Only Ops (`P01–P03`) | `verification/integration/` | P0/P1 | G01–G11 | D02–D08, C05–C15.1 | VERIFIED (offline contracts) |
| 8. Fail-Closed Runner, 35 Targeted Mutants & 70-Obligation Matrix | `verification/`, `verification/acceptance/` | P0 | G01–G11 | Part A, D08, C15/C15.1 | VERIFIED |

## Running the Toolkit

```bash
# Run all 6 standalone modules (fail-closed; exits nonzero if any module is missing, skipped, 0-test, or fails)
python verification/run_all.py

# Machine-readable JSON output for reporting ingestion
python verification/run_all.py --json

# Run all 6 modules plus 35 targeted adversarial mutants
python verification/run_all.py --with-mutations
python -m verification.mutation_suite

# Run the runner & cross-module adversarial unit tests
python -m unittest discover -s verification -p "test_runner_*.py" -v

# Run isolated acceptance harness & C1 contract assertion tests (COMP-13 R2, H01-H04, V01-V07, U01-U05, P01-P03, PG16 semantic catalog, loopback cookie)
python -m unittest discover -s verification/integration -p "test_*.py" -v

# Validate all 70 Final Freeze R2 acceptance obligations (51 legacy + 19 H/V/U/P) & 44-item disposition register
python -m verification.acceptance.matrix
python -m unittest discover -s verification/acceptance -p "test_*.py" -v

# Run full fail-closed C1 acceptance orchestrator (exits 2 NOT_RUN when C1/PG16 unavailable)
python -m verification.acceptance.runner
```

## Important Limitations

- Passing standalone verification toolkit tests does **not** certify C1 application completion or G01–G11 / H01–H04 / V01–V07 / U01–U05 / P01–P03 acceptance.
- Targeted mutations in `verification/mutation_suite.py` verify toolkit rejection boundaries against forged/defective inputs and do **not** represent production-code mutation coverage.
- Production allocator comparison, live PostgreSQL 16 concurrency tests, Google Cloud provider benchmarks, native-speaker review, C1 Playwright browser execution, chosen-target deployment smoke, and independent EGM/AI Council reviews remain `NOT RUN` until executed against the integrated C1 application.
