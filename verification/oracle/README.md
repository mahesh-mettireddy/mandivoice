# Module 1 — Independent Procurement Reference Oracle

Governing contract: **C03**, **C08**, **C15**, **Gate 05**.

## Purpose

Independently verifies MandiVoice's deterministic whole-kilogram procurement engine using bounded exhaustive enumeration over feasible integer allocations rather than copying the production greedy algorithm.

## Objective Hierarchy vs. Canonical Production Ordering

1. Maximize `allocated_kg` (`<= requested_kg`).
2. Minimize `total_cost_paise` for that `allocated_kg`.
3. Minimize `lot_count` (number of selected lots).
4. Break remaining exact mathematical ties deterministically per C08:
   - **`MULTI_LOT`:** prioritize lots ordered by `(rate_paise_per_kg ASC, stock_kg DESC, lot_id ASC)`.
     - Notice: larger stock comes **before** lexicographical `lot_id`. For example, if `LOT_A` (`stock=200`, `₹25`) and `LOT_B` (`stock=300`, `₹25`) serve `requested=250 kg`, `{LOT_B: 250}` uses 1 lot (`lot_count=1`), whereas `{LOT_A: 200, LOT_B: 50}` uses 2 lots. Even when `lot_count` ties (e.g. `LOT_A: 200`, `LOT_B: 200`, `LOT_C: 300` at `₹25` for `400 kg`), `LOT_C` (`300 kg`) is preferred first (`{LOT_C: 300, LOT_A: 100}`), while `equally_optimal_count` records that multiple 2-lot allocations share the same `(qty, cost, lot_count)`.
   - **`SINGLE_LOT` / `UNDECIDED`:** evaluate each eligible lot individually for `q_i = min(stock_i, requested_kg, floor(cap / rate_i))`, then lexicographically pick `(max qty, min cost, min lot_count, lot_id ASC)`.

## Budget & Split Modes

- `BudgetMode.CAPPED` (`budget_paise >= 0`, including `0`): finite cap enforced via exact integer paise.
- `BudgetMode.UNLIMITED` (`budget_paise=None`): explicitly confirmed uncapped budget.
- `BudgetMode.UNKNOWN` (`budget_paise=None`): **never** treated as unlimited; returns `executable=False` (`NEEDS_BUDGET_CONFIRMATION`).
- `SplitMode.UNDECIDED`: computes a non-binding single-lot baseline with `requires_split_confirmation=True`.

## Production Comparison Interface

Compare Codex's future C1 allocator outputs against the oracle without coupling to internal application imports:

```bash
python -m verification.oracle.comparator path/to/batch.json
```

Expected JSON batch schema (core fields required; extended C08 recovery/version/consent metadata fields are verified whenever supplied):

```json
{
  "required_case_ids": ["GOLDEN_A"],
  "cases": [
    {
      "lots": [
        {"lot_id": "LOT_A", "supplier_id": "SUP_A", "stock_kg": 300, "rate_paise_per_kg": 2500, "version": 1}
      ],
      "requested_kg": 500,
      "budget_mode": "CAPPED",
      "budget_paise": 1300000,
      "split_mode": "MULTI_LOT",
      "candidate_result": {
        "case_id": "GOLDEN_A",
        "executable": true,
        "status": "OPTIMAL",
        "allocated_kg": 500,
        "total_cost_paise": 1270000,
        "allocations": {"LOT_A": 300, "LOT_B": 200},
        "requested_kg": 500,
        "shortfall_kg": 0,
        "unused_budget_paise": 30000,
        "selected_versions": {"LOT_A": 1, "LOT_B": 1},
        "selected_suppliers": {"LOT_A": "SUP_A", "LOT_B": "SUP_B"},
        "requires_split_confirmation": false,
        "requires_partial_consent": true,
        "may_proceed_to_review": true,
        "authorizes_commit": false
      }
    }
  ]
}
```

Status normalization accepts `OPTIMAL`/`FULFILLED`/`COMPLETE`, `PARTIAL_OR_SHORTFALL`/`PARTIAL`/`SHORTFALL`, `NEEDS_BUDGET_CONFIRMATION`/`NEEDS_BUDGET`/`UNKNOWN_BUDGET`, `NO_SUPPLY`/`EMPTY_SUPPLY`, and `ZERO_TARGET`. Authorization statuses (`COMMITTED`, `EXECUTED`, `APPROVED`) and `authorizes_commit=true` are rejected because no oracle/planner output may authorize an agreement.

## Running Tests

```bash
python -m unittest discover -s verification/oracle -p "test_*.py" -v
```
