"""Stable production comparison interface and CLI for the procurement oracle (C08/G05).

Allows Codex's eventual C1 production allocator outputs to be compared against
the independent exhaustive reference oracle using a stable JSON/dataclass
contract without coupling to internal application Python import paths.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from verification.oracle.models import (
    BudgetMode,
    ExecutableLot,
    OraclePlanResult,
    OracleValidationError,
    SplitMode,
    require_strict_int,
)
from verification.oracle.solver import solve_exhaustive_reference


@dataclass(frozen=True)
class ProductionAllocationResult:
    """Normalized output from a production or candidate allocator under test."""

    case_id: str
    executable: bool
    status: str
    allocated_kg: int
    total_cost_paise: int
    allocations: dict[str, int]
    notes: str = ""

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ProductionAllocationResult":
        case_id = str(payload.get("case_id", "")).strip()
        if not case_id:
            raise OracleValidationError("ProductionAllocationResult requires non-empty case_id")
        executable = payload.get("executable")
        if not isinstance(executable, bool):
            raise OracleValidationError("ProductionAllocationResult.executable must be bool")
        status = str(payload.get("status", "")).strip()
        if not status:
            raise OracleValidationError("ProductionAllocationResult.status must be non-empty")
        allocated_kg = require_strict_int(payload.get("allocated_kg"), "allocated_kg", min_value=0)
        total_cost_paise = require_strict_int(
            payload.get("total_cost_paise"), "total_cost_paise", min_value=0
        )
        raw_alloc = payload.get("allocations", {})
        if not isinstance(raw_alloc, Mapping):
            raise OracleValidationError("ProductionAllocationResult.allocations must be a mapping")
        allocations: dict[str, int] = {}
        for k, v in raw_alloc.items():
            if not isinstance(k, str) or not k.strip():
                raise OracleValidationError("Allocation lot_id keys must be non-empty strings")
            q = require_strict_int(v, f"allocations[{k!r}]", min_value=0)
            if q > 0:
                allocations[k] = q
        notes = str(payload.get("notes", ""))
        return cls(
            case_id=case_id,
            executable=executable,
            status=status,
            allocated_kg=allocated_kg,
            total_cost_paise=total_cost_paise,
            allocations=allocations,
            notes=notes,
        )


@dataclass(frozen=True)
class ComparisonOutcome:
    case_id: str
    verdict: str  # EXACT_MATCH, TIE_BREAK_MISMATCH, OBJECTIVE_MISMATCH, CONSTRAINT_VIOLATION
    passed: bool
    oracle_objective: tuple[int, int, int]
    candidate_objective: tuple[int, int, int]
    oracle_allocations: dict[str, int]
    candidate_allocations: dict[str, int]
    details: tuple[str, ...]


def compare_allocation_result(
    lots: Sequence[ExecutableLot],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
    candidate: ProductionAllocationResult,
    *,
    oracle_result: OraclePlanResult | None = None,
) -> ComparisonOutcome:
    """Compare a candidate/production allocator result against the reference oracle."""
    oracle = oracle_result or solve_exhaustive_reference(
        lots,
        requested_kg,
        budget_mode,
        budget_paise,
        split_mode=split_mode,
    )
    lot_by_id = {lot.lot_id: lot for lot in lots}
    errors: list[str] = []

    if oracle.budget_mode == BudgetMode.UNKNOWN:
        if candidate.executable:
            errors.append("UNKNOWN budget produced executable=True (must require budget confirmation)")
        if candidate.allocated_kg != 0 or candidate.total_cost_paise != 0 or candidate.allocations:
            errors.append("UNKNOWN budget produced nonzero allocation")
        verdict = "CONSTRAINT_VIOLATION" if errors else "EXACT_MATCH"
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict=verdict,
            passed=not errors,
            oracle_objective=(0, 0, 0),
            candidate_objective=(candidate.allocated_kg, -candidate.total_cost_paise, -len(candidate.allocations)),
            oracle_allocations={},
            candidate_allocations=dict(candidate.allocations),
            details=tuple(errors) if errors else ("UNKNOWN budget properly blocked executable plan.",),
        )

    # Check structural & commercial constraint feasibility of candidate
    sum_qty = sum(candidate.allocations.values())
    if sum_qty != candidate.allocated_kg:
        errors.append(
            f"Declared allocated_kg ({candidate.allocated_kg}) != sum(allocations) ({sum_qty})"
        )
    if sum_qty > requested_kg:
        errors.append(f"Allocated quantity {sum_qty} exceeds requested_kg {requested_kg}")

    if split_mode in (SplitMode.SINGLE_LOT, SplitMode.UNDECIDED) and len(candidate.allocations) > 1:
        errors.append(
            f"Single-lot mode violated: selected {len(candidate.allocations)} lots"
        )

    recomputed_cost = 0
    for lot_id, qty in candidate.allocations.items():
        lot = lot_by_id.get(lot_id)
        if lot is None:
            errors.append(f"Selected non-eligible or unknown lot_id: {lot_id!r}")
            continue
        if qty > lot.stock_kg:
            errors.append(f"Lot {lot_id}: allocated {qty} > stock {lot.stock_kg}")
        recomputed_cost += qty * lot.rate_paise_per_kg

    if recomputed_cost != candidate.total_cost_paise:
        errors.append(
            f"Declared total_cost_paise ({candidate.total_cost_paise}) != recomputed ({recomputed_cost})"
        )
    if budget_mode == BudgetMode.CAPPED and budget_paise is not None and recomputed_cost > budget_paise:
        errors.append(f"Cost {recomputed_cost} exceeds budget_paise {budget_paise}")

    oracle_obj = (oracle.allocated_kg, -oracle.total_cost_paise, -oracle.lot_count)
    cand_obj = (candidate.allocated_kg, -candidate.total_cost_paise, -len(candidate.allocations))

    if errors:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="CONSTRAINT_VIOLATION",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle.allocation_map(),
            candidate_allocations=dict(candidate.allocations),
            details=tuple(errors),
        )

    if cand_obj != oracle_obj:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="OBJECTIVE_MISMATCH",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle.allocation_map(),
            candidate_allocations=dict(candidate.allocations),
            details=(
                f"Objective mismatch: candidate={cand_obj} vs oracle={oracle_obj}",
            ),
        )

    oracle_map = oracle.allocation_map()
    if candidate.allocations != oracle_map:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="TIE_BREAK_MISMATCH",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle_map,
            candidate_allocations=dict(candidate.allocations),
            details=(
                f"Optimal objective achieved ({oracle_obj}) with {oracle.equally_optimal_count} tied optima, "
                f"but allocation differs from canonical tie-rule {oracle.canonical_tie_rule}.",
            ),
        )

    return ComparisonOutcome(
        case_id=candidate.case_id,
        verdict="EXACT_MATCH",
        passed=True,
        oracle_objective=oracle_obj,
        candidate_objective=cand_obj,
        oracle_allocations=oracle_map,
        candidate_allocations=dict(candidate.allocations),
        details=("Exact objective and canonical allocation match.",),
    )


def compare_batch_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Compare a JSON batch of test cases and candidate outputs against the oracle."""
    cases = payload.get("cases")
    if not isinstance(cases, list):
        raise OracleValidationError("Batch payload must contain a 'cases' list")

    outcomes: list[dict[str, Any]] = []
    passed_count = 0
    for idx, entry in enumerate(cases):
        if not isinstance(entry, Mapping):
            raise OracleValidationError(f"cases[{idx}] must be an object")
        lots = [
            ExecutableLot(
                lot_id=lot["lot_id"],
                supplier_id=lot["supplier_id"],
                stock_kg=lot["stock_kg"],
                rate_paise_per_kg=lot["rate_paise_per_kg"],
                version=lot.get("version", 1),
            )
            for lot in entry["lots"]
        ]
        requested_kg = entry["requested_kg"]
        budget_mode = BudgetMode(entry["budget_mode"])
        budget_paise = entry.get("budget_paise")
        split_mode = SplitMode(entry.get("split_mode", "MULTI_LOT"))
        cand = ProductionAllocationResult.from_dict(entry["candidate_result"])
        out = compare_allocation_result(
            lots, requested_kg, budget_mode, budget_paise, split_mode, cand
        )
        if out.passed:
            passed_count += 1
        outcomes.append(
            {
                "case_id": out.case_id,
                "verdict": out.verdict,
                "passed": out.passed,
                "oracle_objective": list(out.oracle_objective),
                "candidate_objective": list(out.candidate_objective),
                "oracle_allocations": out.oracle_allocations,
                "candidate_allocations": out.candidate_allocations,
                "details": list(out.details),
            }
        )

    return {
        "total_cases": len(outcomes),
        "passed_cases": passed_count,
        "failed_cases": len(outcomes) - passed_count,
        "outcomes": outcomes,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare production procurement allocator JSON batch against the reference oracle."
    )
    parser.add_argument("batch_json", type=Path, help="Path to JSON batch file")
    args = parser.parse_args(argv)
    payload = json.loads(args.batch_json.read_text(encoding="utf-8"))
    report = compare_batch_payload(payload)
    print(json.dumps(report, indent=2))
    return 0 if report["failed_cases"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
