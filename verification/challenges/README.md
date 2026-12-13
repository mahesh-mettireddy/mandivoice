# Module 3 — Off-Script Mentor Challenge Suite

Governing gates: **G01–G11** (`C03`, `C06`–`C13`, `C15`).

## Contents

- `scenarios.json`: 26 parameterized, non-hardcoded challenge scenarios covering seller/buyer registration, independent pricing, procurement planning & adaptive recovery, supplier exclusions, Wishu multilingual/ambiguous/correction/cancellation turns, fixed-pack rejection, privacy canary & auth boundaries, expired/stale proposals, rejection/dismissal, idempotency, counteroffer invalidation, provider fallback, missing market data, bilateral commit, stock/goal ledger consistency, lost-response reconciliation, and PostgreSQL 16 concurrency races.
- `schema.py`: Validates scenario definitions, duplicate IDs, full `G01`–`G11` coverage, Module 2 fixture cross-references, and C03 mentor parameter bounds.
- `evaluator.py`: Dynamically instantiates parameterized challenges using Module 1's procurement oracle, filters by gate/role, renders mentor challenge cards, and validates live C1 execution results.
- `MENTOR_GUIDE.md`: Compact guide for running unscripted mentor challenges.

## Future C1 Integration Adapter Boundary

When C1 is running, an external harness (or Playwright/HTTP runner) executes each scenario using arbitrary mentor variables and produces a JSON results payload:

```json
{
  "results": [
    {
      "scenario_id": "CHAL_03_BUYER_GOAL_CREATE",
      "status": "PASS",
      "parameters": {"requested_kg": 450, "budget_paise": 1200000},
      "observed_procurement": {
        "allocated_kg": 450,
        "total_cost_paise": 1140000,
        "shortfall_kg": 0,
        "allocations": {"LOT_A": 300, "LOT_B": 150}
      },
      "forbidden_outcomes_observed": [],
      "evidence": {"http_status": 200, "request_id": "req-123"}
    }
  ]
}
```

Validate live results via:

```bash
python -m verification.challenges.evaluator --results path/to/live_results.json
```

Scenario definition validation does **not** execute the live application; all 26 live challenges remain `NOT RUN` until C1 evidence is supplied.
