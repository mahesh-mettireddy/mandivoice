# Module 5 — Acceptance Evidence and Reporting

Governing sections: **B16**, **C15**, **Gates G01–G11**.

## Purpose

Consolidates actual execution outputs (Pytest JUnit XML, `run_all.py --json`, and Modules 1–4 & 6 JSON reports) into reproducible, redacted JSON, standalone escaped HTML, and Markdown summaries.

## Guarantees

- Strictly separates **implementation status** (`BUILT`, `PARTIAL`, `PLANNED`, `BLOCKED`) from **execution status** (`PASS`, `FAIL`, `NOT_RUN`).
- Strictly separates standalone toolkit verification from external C1 application evidence (`production_allocator_comparison`, `integrated_postgresql_tests`, `provider_feasibility_testing`, `native_speaker_review`, `real_browser_verification`, `actual_deployment_verification`).
- Never infers `p95` latency from a median; never marks synthetic voice fixtures as fluent-speaker-reviewed.
- Escapes all untrusted HTML content (`html.escape(..., quote=True)`) and redacts credentials, DB passwords, and personal emails.

## Commands

```bash
# Consolidate toolkit evidence into JSON, HTML, and Markdown
python -m verification.reporting.render --revision <sha> --toolkit-json verification/evidence/toolkit_run.json --market-json verification/evidence/market_snapshot_audit_2026_12_12.json --out-dir verification/evidence

# Run Module 5 unit tests
python -m unittest discover -s verification/reporting -p "test_*.py" -v
```
