# MandiVoice Independent Verification Toolkit

Independent, fail-closed deterministic verification suite for MandiVoice Revision C1, residing exclusively under `verification/` on branch `test/verification-toolkit`.

## Scope and Ownership

- **Toolkit owner:** Independent Verification Engineering Mission (`verification/` only).
- **Application owner:** Codex (backend, PostgreSQL migrations, Wishu harness, provider adapters, frontend, and final integration).
- **Runtime dependencies:** Python 3.11+ standard library only (`unittest`, `argparse`, `json`, `pathlib`, `decimal`, `itertools`, `xml.etree.ElementTree`, `html`). Zero web frameworks, cloud SDKs, database drivers, or paid AI/speech SDKs.

## Modules

| Module | Directory | Priority | Primary Gates | Governing Clauses | Status |
|---|---|---|---|---|---|
| 1. Independent Procurement Reference Oracle | `verification/oracle/` | P0 | G05 | C03, C08, C15 | VERIFIED |
| 2. Multilingual Extraction Verification | `verification/voice/` | P0 | G02 | B16, C09, C15 | VERIFIED |
| 3. Off-Script Mentor Challenge Suite | `verification/challenges/` | P0 | G01–G11 | C03–C15 | VERIFIED |
| 4. Market-Data Integrity Checker | `verification/market/` | P1 | G03 | C08 | VERIFIED |
| 5. Acceptance Evidence & Reporting | `verification/reporting/` | P1 | G01–G11 | B16, C15 | VERIFIED |
| 6. Responsive UI & Accessibility Verification | `verification/responsive/` | P2 | G10 | C13, C15, Stitch UI/UX | VERIFIED |
| 7. Fail-Closed Runner & Mutation Harness | `verification/` (`run_all.py`, `mutation_suite.py`) | P0 | G01–G11 | B16, C15 | VERIFIED |

## Running the Toolkit

```bash
# Run all 6 standalone modules (fail-closed; exits nonzero if any module is missing, skipped, 0-test, or fails)
python verification/run_all.py

# Machine-readable JSON output for reporting ingestion
python verification/run_all.py --json

# Run all 6 modules plus targeted adversarial mutation suite
python verification/run_all.py --with-mutations

# Run a single module (marks execution_scope=PARTIAL_MODULE, complete_toolkit_accepted=false)
python verification/run_all.py --module oracle

# Run the runner & cross-module adversarial unit tests
python -m unittest discover -s verification -p "test_runner_*.py" -v

# Run isolated acceptance harness & C1 contract assertion tests
python -m unittest discover -s verification/integration -p "test_*.py" -v

# Validate 51 frozen G01-G11 obligations & 44-item Phase A disposition register
python -m verification.acceptance.matrix
python -m unittest discover -s verification/acceptance -p "test_*.py" -v

# Run full fail-closed C1 acceptance orchestrator (exits 2 NOT_RUN when C1/PG16 unavailable)
python -m verification.acceptance.runner

# Run standalone targeted mutation checks
python -m verification.mutation_suite
```

## Important Limitations

- Passing standalone verification toolkit tests does **not** certify C1 application completion or G01–G11 acceptance.
- Targeted mutations in `verification/mutation_suite.py` verify toolkit rejection boundaries against forged/defective inputs and do **not** represent production code mutation coverage.
- Production allocator comparison, PostgreSQL 16 concurrency tests, Google Cloud provider benchmarks, native-speaker review, C1 browser E2E, and live deployment remain `NOT RUN` until executed against the integrated C1 application.
