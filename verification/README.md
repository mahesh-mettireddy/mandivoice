# MandiVoice Independent Verification Toolkit

Independent, deterministic verification suite for MandiVoice Revision C1, residing exclusively under `verification/` on branch `test/verification-toolkit`.

## Scope and Ownership

- **Toolkit owner:** Independent Verification Engineering Mission (`verification/` only).
- **Application owner:** Codex (backend, PostgreSQL migrations, Wishu harness, provider adapters, frontend, and final integration).
- **Runtime dependencies:** Python 3.11+ standard library only (`unittest`, `argparse`, `json`, `pathlib`, `decimal`, `itertools`, `xml.etree.ElementTree`, `html`). Zero web frameworks, cloud SDKs, database drivers, or paid AI/speech SDKs.

## Modules

| Module | Directory | Priority | Primary Gates | Governing Clauses | Status |
|---|---|---|---|---|---|
| 1. Independent Procurement Reference Oracle | `verification/oracle/` | P0 | G05 | C03, C08, C15 | VERIFIED |
| 2. Multilingual Extraction Verification | `verification/voice/` | P0 | G02 | B16, C09, C15 | NOT_STARTED |
| 3. Off-Script Mentor Challenge Suite | `verification/challenges/` | P0 | G01–G11 | C03–C15 | NOT_STARTED |
| 4. Market-Data Integrity Checker | `verification/market/` | P1 | G03 | C08 | NOT_STARTED |
| 5. Acceptance Evidence & Reporting | `verification/reporting/` | P1 | G01–G11 | B16, C15 | NOT_STARTED |
| 6. Responsive UI & Accessibility Verification | `verification/responsive/` | P2 | G10 | C13, C15, Stitch UI/UX | NOT_STARTED |

## Running the Toolkit

```bash
# Run all completed standalone modules
python verification/run_all.py

# Run a single module
python verification/run_all.py --module oracle
```

## Important Limitations

- Passing standalone verification toolkit tests does **not** certify C1 application completion or G01–G11 acceptance.
- Production allocator comparison, PostgreSQL 16 concurrency tests, Google Cloud provider benchmarks, native-speaker review, C1 browser E2E, and live deployment remain `NOT RUN` until executed against the integrated C1 application.
