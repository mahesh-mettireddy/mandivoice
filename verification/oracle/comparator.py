"""Stable production comparison interface and CLI for the procurement oracle (C03/C08/G05).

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
    MAX_MONEY_PAISE,
    MAX_QTY_KG,
    BudgetMode,
    CandidateRecord,
    ExecutableLot,
    GoalSpec,
    OraclePlanResult,
    OracleValidationError,
    SourceKind,
    SplitMode,
    require_strict_int,
)
from verification.oracle.recovery import RecoveryPreview, compute_recovery_preview
from verification.oracle.solver import solve_exhaustive_reference

STATUS_NORMALIZATION_MAP: dict[str, str] = {
    "OPTIMAL": "OPTIMAL",
    "FULFILLED": "OPTIMAL",
    "COMPLETE": "OPTIMAL",
    "FULL_FULFILLMENT": "OPTIMAL",
    "PARTIAL_OR_SHORTFALL": "PARTIAL_OR_SHORTFALL",
    "PARTIAL": "PARTIAL_OR_SHORTFALL",
    "SHORTFALL": "PARTIAL_OR_SHORTFALL",
    "PARTIAL_FULFILLMENT": "PARTIAL_OR_SHORTFALL",
    "NEEDS_BUDGET_CONFIRMATION": "NEEDS_BUDGET_CONFIRMATION",
    "NEEDS_BUDGET": "NEEDS_BUDGET_CONFIRMATION",
    "UNKNOWN_BUDGET": "NEEDS_BUDGET_CONFIRMATION",
    "BUDGET_REQUIRED": "NEEDS_BUDGET_CONFIRMATION",
    "NO_SUPPLY": "NO_SUPPLY",
    "EMPTY_SUPPLY": "NO_SUPPLY",
    "UNAVAILABLE_SUPPLY": "NO_SUPPLY",
    "ZERO_TARGET": "ZERO_TARGET",
}

FORBIDDEN_AUTHORIZATION_STATUSES: frozenset[str] = frozenset(
    {"COMMITTED", "EXECUTED", "APPROVED", "AGREEMENT_CREATED", "AUTHORIZED"}
)


def normalize_plan_status(raw_status: str) -> str:
    """Normalize production status labels into canonical oracle statuses."""
    cleaned = raw_status.strip().upper()
    if cleaned in FORBIDDEN_AUTHORIZATION_STATUSES:
        return "AUTHORIZATION_BOUNDARY_VIOLATION"
    return STATUS_NORMALIZATION_MAP.get(cleaned, f"UNRECOGNIZED:{cleaned}")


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
    # Optional C08 commercial & recovery metadata (strictly checked when supplied)
    requested_kg: int | None = None
    shortfall_kg: int | None = None
    physical_shortfall_kg: int | None = None
    budget_shortfall_kg: int | None = None
    unused_budget_paise: int | None = None
    additional_budget_for_full_paise: int | None = None
    additional_budget_completes_goal: bool | None = None
    considered_lot_ids: tuple[str, ...] | None = None
    selected_versions: dict[str, int] | None = None
    selected_suppliers: dict[str, str] | None = None
    requires_split_confirmation: bool | None = None
    requires_partial_consent: bool | None = None
    bounded_subset: bool | None = None
    globally_optimal_claimed: bool | None = None
    may_proceed_to_review: bool | None = None
    authorizes_commit: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.case_id, str) or not self.case_id.strip():
            raise OracleValidationError("ProductionAllocationResult requires non-empty case_id")
        if not isinstance(self.executable, bool):
            raise OracleValidationError("ProductionAllocationResult.executable must be bool")
        if not isinstance(self.status, str) or not self.status.strip():
            raise OracleValidationError("ProductionAllocationResult.status must be non-empty")
        require_strict_int(
            self.allocated_kg, "allocated_kg", min_value=0, max_value=MAX_QTY_KG
        )
        require_strict_int(
            self.total_cost_paise, "total_cost_paise", min_value=0, max_value=MAX_MONEY_PAISE
        )
        if not isinstance(self.allocations, Mapping):
            raise OracleValidationError("ProductionAllocationResult.allocations must be a mapping")
        cleaned_alloc: dict[str, int] = {}
        for k, v in self.allocations.items():
            if not isinstance(k, str) or not k.strip():
                raise OracleValidationError("Allocation lot_id keys must be non-empty strings")
            q = require_strict_int(v, f"allocations[{k!r}]", min_value=0, max_value=MAX_QTY_KG)
            if q > 0:
                cleaned_alloc[k] = q
        object.__setattr__(self, "allocations", cleaned_alloc)

        for opt_int_name in (
            "requested_kg",
            "shortfall_kg",
            "physical_shortfall_kg",
            "budget_shortfall_kg",
            "unused_budget_paise",
            "additional_budget_for_full_paise",
        ):
            val = getattr(self, opt_int_name)
            if val is not None:
                require_strict_int(val, opt_int_name, min_value=0, max_value=MAX_MONEY_PAISE)

        for opt_bool_name in (
            "additional_budget_completes_goal",
            "requires_split_confirmation",
            "requires_partial_consent",
            "bounded_subset",
            "globally_optimal_claimed",
            "may_proceed_to_review",
            "authorizes_commit",
        ):
            val = getattr(self, opt_bool_name)
            if val is not None and not isinstance(val, bool):
                raise OracleValidationError(f"{opt_bool_name} must be bool")

        if self.selected_versions is not None:
            if not isinstance(self.selected_versions, Mapping):
                raise OracleValidationError("selected_versions must be a mapping")
            for k, v in self.selected_versions.items():
                if not isinstance(k, str) or not k.strip():
                    raise OracleValidationError("selected_versions keys must be non-empty strings")
                require_strict_int(v, f"selected_versions[{k!r}]", min_value=1)

        if self.selected_suppliers is not None:
            if not isinstance(self.selected_suppliers, Mapping):
                raise OracleValidationError("selected_suppliers must be a mapping")
            for k, v in self.selected_suppliers.items():
                if not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip():
                    raise OracleValidationError("selected_suppliers entries must be non-empty strings")

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ProductionAllocationResult":
        if not isinstance(payload, Mapping):
            raise OracleValidationError("ProductionAllocationResult payload must be a mapping")
        considered = payload.get("considered_lot_ids")
        if considered is not None:
            if not isinstance(considered, list) or not all(
                isinstance(x, str) and x.strip() for x in considered
            ):
                raise OracleValidationError("considered_lot_ids must be a list of strings")
            considered_tup: tuple[str, ...] | None = tuple(considered)
        else:
            considered_tup = None

        return cls(
            case_id=payload.get("case_id", ""),
            executable=payload.get("executable"),  # type: ignore[arg-type]
            status=payload.get("status", ""),
            allocated_kg=payload.get("allocated_kg"),  # type: ignore[arg-type]
            total_cost_paise=payload.get("total_cost_paise"),  # type: ignore[arg-type]
            allocations=payload.get("allocations", {}),
            notes=str(payload.get("notes", "")),
            requested_kg=payload.get("requested_kg"),
            shortfall_kg=payload.get("shortfall_kg"),
            physical_shortfall_kg=payload.get("physical_shortfall_kg"),
            budget_shortfall_kg=payload.get("budget_shortfall_kg"),
            unused_budget_paise=payload.get("unused_budget_paise"),
            additional_budget_for_full_paise=payload.get("additional_budget_for_full_paise"),
            additional_budget_completes_goal=payload.get("additional_budget_completes_goal"),
            considered_lot_ids=considered_tup,
            selected_versions=payload.get("selected_versions"),
            selected_suppliers=payload.get("selected_suppliers"),
            requires_split_confirmation=payload.get("requires_split_confirmation"),
            requires_partial_consent=payload.get("requires_partial_consent"),
            bounded_subset=payload.get("bounded_subset"),
            globally_optimal_claimed=payload.get("globally_optimal_claimed"),
            may_proceed_to_review=payload.get("may_proceed_to_review"),
            authorizes_commit=payload.get("authorizes_commit", False),
        )


@dataclass(frozen=True)
class ComparisonOutcome:
    case_id: str
    verdict: str  # EXACT_MATCH, EXECUTABLE_MISMATCH, STATUS_MISMATCH, METADATA_MISMATCH, TIE_BREAK_MISMATCH, OBJECTIVE_MISMATCH, CONSTRAINT_VIOLATION
    passed: bool
    oracle_objective: tuple[int, int, int]
    candidate_objective: tuple[int, int, int]
    oracle_allocations: dict[str, int]
    candidate_allocations: dict[str, int]
    oracle_status: str
    normalized_candidate_status: str
    details: tuple[str, ...]


def _check_extended_metadata(
    candidate: ProductionAllocationResult,
    oracle: OraclePlanResult,
    lot_by_id: Mapping[str, ExecutableLot],
    recovery_preview: RecoveryPreview | None,
) -> tuple[list[str], list[str]]:
    """Return (constraint_errors, metadata_mismatches)."""
    constraint_errors: list[str] = []
    meta_errors: list[str] = []

    if candidate.authorizes_commit:
        constraint_errors.append(
            "Oracle/planner output cannot set authorizes_commit=True (human approval required)."
        )

    if candidate.requested_kg is not None and candidate.requested_kg != oracle.requested_kg:
        meta_errors.append(
            f"requested_kg mismatch: got {candidate.requested_kg}, expected {oracle.requested_kg}"
        )
    if candidate.shortfall_kg is not None and candidate.shortfall_kg != oracle.shortfall_kg:
        meta_errors.append(
            f"shortfall_kg mismatch: got {candidate.shortfall_kg}, expected {oracle.shortfall_kg}"
        )
    if candidate.unused_budget_paise is not None:
        if oracle.unused_budget_paise is None:
            meta_errors.append(
                f"unused_budget_paise={candidate.unused_budget_paise} reported when budget mode is {oracle.budget_mode.value}"
            )
        elif candidate.unused_budget_paise != oracle.unused_budget_paise:
            meta_errors.append(
                f"unused_budget_paise mismatch: got {candidate.unused_budget_paise}, expected {oracle.unused_budget_paise}"
            )

    if candidate.considered_lot_ids is not None:
        if set(candidate.considered_lot_ids) != set(oracle.considered_lot_ids):
            meta_errors.append(
                f"considered_lot_ids mismatch: got {sorted(candidate.considered_lot_ids)}, expected {sorted(oracle.considered_lot_ids)}"
            )

    if candidate.selected_versions is not None:
        for lid in candidate.allocations:
            lot = lot_by_id.get(lid)
            if lot is not None and candidate.selected_versions.get(lid) != lot.version:
                meta_errors.append(
                    f"selected_versions[{lid!r}] mismatch: got {candidate.selected_versions.get(lid)!r}, expected {lot.version}"
                )

    if candidate.selected_suppliers is not None:
        for lid in candidate.allocations:
            lot = lot_by_id.get(lid)
            if lot is not None and candidate.selected_suppliers.get(lid) != lot.supplier_id:
                meta_errors.append(
                    f"selected_suppliers[{lid!r}] mismatch: got {candidate.selected_suppliers.get(lid)!r}, expected {lot.supplier_id!r}"
                )

    if (
        candidate.requires_split_confirmation is not None
        and candidate.requires_split_confirmation != oracle.requires_split_confirmation
    ):
        meta_errors.append(
            f"requires_split_confirmation mismatch: got {candidate.requires_split_confirmation}, expected {oracle.requires_split_confirmation}"
        )

    if (
        candidate.requires_partial_consent is not None
        and candidate.requires_partial_consent != oracle.requires_partial_consent
    ):
        meta_errors.append(
            f"requires_partial_consent mismatch: got {candidate.requires_partial_consent}, expected {oracle.requires_partial_consent}"
        )

    if candidate.bounded_subset is not None and candidate.bounded_subset != oracle.bounded_subset:
        meta_errors.append(
            f"bounded_subset mismatch: got {candidate.bounded_subset}, expected {oracle.bounded_subset}"
        )

    if candidate.globally_optimal_claimed is not None:
        if oracle.bounded_subset and candidate.globally_optimal_claimed:
            constraint_errors.append(
                "False global-optimality claim: globally_optimal_claimed=True on bounded subset"
            )
        elif candidate.globally_optimal_claimed != oracle.globally_optimal_claimed:
            meta_errors.append(
                f"globally_optimal_claimed mismatch: got {candidate.globally_optimal_claimed}, expected {oracle.globally_optimal_claimed}"
            )

    if candidate.may_proceed_to_review is not None:
        expected_review_ready = oracle.executable and oracle.allocated_kg > 0
        if candidate.may_proceed_to_review and not expected_review_ready:
            constraint_errors.append(
                "Non-executable or empty plan marked may_proceed_to_review=True"
            )
        elif candidate.may_proceed_to_review != expected_review_ready:
            meta_errors.append(
                f"may_proceed_to_review mismatch: got {candidate.may_proceed_to_review}, expected {expected_review_ready}"
            )

    if recovery_preview is not None:
        if (
            candidate.physical_shortfall_kg is not None
            and candidate.physical_shortfall_kg != recovery_preview.physical_shortfall_kg
        ):
            meta_errors.append(
                f"physical_shortfall_kg mismatch: got {candidate.physical_shortfall_kg}, expected {recovery_preview.physical_shortfall_kg}"
            )
        if (
            candidate.budget_shortfall_kg is not None
            and candidate.budget_shortfall_kg != recovery_preview.budget_shortfall_kg
        ):
            meta_errors.append(
                f"budget_shortfall_kg mismatch: got {candidate.budget_shortfall_kg}, expected {recovery_preview.budget_shortfall_kg}"
            )
        if candidate.additional_budget_completes_goal is not None:
            if (
                candidate.additional_budget_completes_goal
                != recovery_preview.additional_budget_completes_goal
            ):
                meta_errors.append(
                    f"additional_budget_completes_goal mismatch: got {candidate.additional_budget_completes_goal}, expected {recovery_preview.additional_budget_completes_goal}"
                )
        if candidate.additional_budget_for_full_paise is not None:
            if recovery_preview.additional_budget_for_full_paise is None:
                meta_errors.append(
                    f"additional_budget_for_full_paise={candidate.additional_budget_for_full_paise} reported when physical supply cannot complete goal"
                )
            elif (
                candidate.additional_budget_for_full_paise
                != recovery_preview.additional_budget_for_full_paise
            ):
                meta_errors.append(
                    f"additional_budget_for_full_paise mismatch: got {candidate.additional_budget_for_full_paise}, expected {recovery_preview.additional_budget_for_full_paise}"
                )

    return constraint_errors, meta_errors


def compare_allocation_result(
    lots: Sequence[ExecutableLot],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
    candidate: ProductionAllocationResult,
    *,
    oracle_result: OraclePlanResult | None = None,
    recovery_preview: RecoveryPreview | None = None,
) -> ComparisonOutcome:
    """Compare a candidate/production allocator result against the reference oracle."""
    if not isinstance(candidate, ProductionAllocationResult):
        raise OracleValidationError("candidate must be ProductionAllocationResult")

    req_kg = require_strict_int(requested_kg, "requested_kg", min_value=0, max_value=MAX_QTY_KG)
    if budget_mode == BudgetMode.CAPPED:
        if budget_paise is None:
            raise OracleValidationError("budget_paise required for CAPPED mode")
        require_strict_int(budget_paise, "budget_paise", min_value=0, max_value=MAX_MONEY_PAISE)
    elif budget_paise is not None:
        raise OracleValidationError(f"budget_paise must be None for {budget_mode.value}")

    oracle = oracle_result or solve_exhaustive_reference(
        lots,
        req_kg,
        budget_mode,
        budget_paise,
        split_mode=split_mode,
    )
    if recovery_preview is None and any(
        x is not None
        for x in (
            candidate.physical_shortfall_kg,
            candidate.budget_shortfall_kg,
            candidate.additional_budget_for_full_paise,
            candidate.additional_budget_completes_goal,
        )
    ):
        cand_recs = [
            CandidateRecord(
                record_id=l.lot_id,
                supplier_id=l.supplier_id,
                source_kind=l.source_kind,
                status="PUBLISHED",
                commodity="Commodity",
                stock_kg=l.stock_kg,
                rate_paise_per_kg=l.rate_paise_per_kg,
                version=l.version,
            )
            for l in lots
        ]
        goal_for_prev = GoalSpec(
            requested_kg=req_kg,
            budget_mode=budget_mode,
            budget_paise=budget_paise,
            commodity="Commodity",
            split_mode=split_mode,
        )
        recovery_preview = compute_recovery_preview(cand_recs, goal_for_prev)

    lot_by_id = {lot.lot_id: lot for lot in lots}
    errors: list[str] = []
    norm_status = normalize_plan_status(candidate.status)

    if norm_status == "AUTHORIZATION_BOUNDARY_VIOLATION":
        errors.append(
            f"Status {candidate.status!r} violates authorization boundary: oracle/planner cannot authorize a commit"
        )

    # Check structural & commercial constraint feasibility of candidate
    if oracle.budget_mode == BudgetMode.UNKNOWN:
        if candidate.executable:
            errors.append(
                "UNKNOWN budget produced executable=True (must require budget confirmation)"
            )
        if candidate.allocated_kg != 0 or candidate.total_cost_paise != 0 or candidate.allocations:
            errors.append("UNKNOWN budget produced nonzero allocation")
    else:
        sum_qty = sum(candidate.allocations.values())
        if sum_qty != candidate.allocated_kg:
            errors.append(
                f"Declared allocated_kg ({candidate.allocated_kg}) != sum(allocations) ({sum_qty})"
            )
        if sum_qty > req_kg:
            errors.append(f"Allocated quantity {sum_qty} exceeds requested_kg {req_kg}")

        if (
            split_mode in (SplitMode.SINGLE_LOT, SplitMode.UNDECIDED)
            and len(candidate.allocations) > 1
        ):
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
        if (
            budget_mode == BudgetMode.CAPPED
            and budget_paise is not None
            and recomputed_cost > budget_paise
        ):
            errors.append(f"Cost {recomputed_cost} exceeds budget_paise {budget_paise}")

    ext_constraints, ext_meta = _check_extended_metadata(
        candidate, oracle, lot_by_id, recovery_preview
    )
    errors.extend(ext_constraints)

    oracle_obj = (oracle.allocated_kg, -oracle.total_cost_paise, -oracle.lot_count)
    cand_obj = (
        candidate.allocated_kg,
        -candidate.total_cost_paise,
        -len(candidate.allocations),
    )

    if errors:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="CONSTRAINT_VIOLATION",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle.allocation_map(),
            candidate_allocations=dict(candidate.allocations),
            oracle_status=oracle.status,
            normalized_candidate_status=norm_status,
            details=tuple(errors),
        )

    if candidate.executable != oracle.executable:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="EXECUTABLE_MISMATCH",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle.allocation_map(),
            candidate_allocations=dict(candidate.allocations),
            oracle_status=oracle.status,
            normalized_candidate_status=norm_status,
            details=(
                f"Executable flag mismatch: candidate.executable={candidate.executable} vs oracle.executable={oracle.executable}",
            ),
        )

    if oracle.budget_mode != BudgetMode.UNKNOWN and cand_obj != oracle_obj:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="OBJECTIVE_MISMATCH",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle.allocation_map(),
            candidate_allocations=dict(candidate.allocations),
            oracle_status=oracle.status,
            normalized_candidate_status=norm_status,
            details=(
                f"Objective mismatch: candidate={cand_obj} vs oracle={oracle_obj}",
            ),
        )

    oracle_map = oracle.allocation_map()
    if oracle.budget_mode != BudgetMode.UNKNOWN and candidate.allocations != oracle_map:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="TIE_BREAK_MISMATCH",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle_map,
            candidate_allocations=dict(candidate.allocations),
            oracle_status=oracle.status,
            normalized_candidate_status=norm_status,
            details=(
                f"Optimal objective achieved ({oracle_obj}) with {oracle.equally_optimal_count} tied optima, "
                f"but allocation differs from canonical tie-rule {oracle.canonical_tie_rule}.",
            ),
        )

    if norm_status != oracle.status:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="STATUS_MISMATCH",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle_map,
            candidate_allocations=dict(candidate.allocations),
            oracle_status=oracle.status,
            normalized_candidate_status=norm_status,
            details=(
                f"Normalized status mismatch: candidate={candidate.status!r} (-> {norm_status}) vs oracle={oracle.status!r}",
            ),
        )

    if ext_meta:
        return ComparisonOutcome(
            case_id=candidate.case_id,
            verdict="METADATA_MISMATCH",
            passed=False,
            oracle_objective=oracle_obj,
            candidate_objective=cand_obj,
            oracle_allocations=oracle_map,
            candidate_allocations=dict(candidate.allocations),
            oracle_status=oracle.status,
            normalized_candidate_status=norm_status,
            details=tuple(ext_meta),
        )

    return ComparisonOutcome(
        case_id=candidate.case_id,
        verdict="EXACT_MATCH",
        passed=True,
        oracle_objective=oracle_obj,
        candidate_objective=cand_obj,
        oracle_allocations=oracle_map,
        candidate_allocations=dict(candidate.allocations),
        oracle_status=oracle.status,
        normalized_candidate_status=norm_status,
        details=("Exact objective, status, executable flag, and canonical allocation match.",),
    )


def compare_batch_payload(
    payload: Mapping[str, Any],
    *,
    required_case_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Compare a JSON batch of test cases and candidate outputs against the oracle."""
    if not isinstance(payload, Mapping):
        raise OracleValidationError("Batch payload must be a JSON object")
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise OracleValidationError("Batch payload must contain a non-empty 'cases' list")

    req_ids = list(required_case_ids) if required_case_ids is not None else list(
        payload.get("required_case_ids", [])
    )

    seen_case_ids: set[str] = set()
    outcomes: list[dict[str, Any]] = []
    passed_count = 0

    for idx, entry in enumerate(cases):
        if not isinstance(entry, Mapping):
            raise OracleValidationError(f"cases[{idx}] must be an object")
        raw_lots = entry.get("lots")
        if not isinstance(raw_lots, list):
            raise OracleValidationError(f"cases[{idx}].lots must be a list")

        lots = [
            ExecutableLot(
                lot_id=lot["lot_id"],
                supplier_id=lot["supplier_id"],
                stock_kg=lot["stock_kg"],
                rate_paise_per_kg=lot["rate_paise_per_kg"],
                version=lot.get("version", 1),
                unit=lot.get("unit", "kg"),
                pack_type=lot.get("pack_type", "DIVISIBLE_KG"),
                source_kind=SourceKind(lot.get("source_kind", "PUBLISHED_LISTING")),
            )
            for lot in raw_lots
        ]
        requested_kg = entry["requested_kg"]
        budget_mode = BudgetMode(entry["budget_mode"])
        budget_paise = entry.get("budget_paise")
        split_mode = SplitMode(entry.get("split_mode", "MULTI_LOT"))
        bounded_subset = bool(entry.get("bounded_subset", False))
        cand = ProductionAllocationResult.from_dict(entry["candidate_result"])

        if cand.case_id in seen_case_ids:
            raise OracleValidationError(f"Duplicate case_id in batch: {cand.case_id!r}")
        seen_case_ids.add(cand.case_id)

        oracle_res = solve_exhaustive_reference(
            lots,
            requested_kg,
            budget_mode,
            budget_paise,
            split_mode=split_mode,
            bounded_subset=bounded_subset,
        )
        out = compare_allocation_result(
            lots,
            requested_kg,
            budget_mode,
            budget_paise,
            split_mode,
            cand,
            oracle_result=oracle_res,
        )
        if out.passed:
            passed_count += 1
        outcomes.append(
            {
                "case_id": out.case_id,
                "verdict": out.verdict,
                "passed": out.passed,
                "oracle_status": out.oracle_status,
                "normalized_candidate_status": out.normalized_candidate_status,
                "oracle_objective": list(out.oracle_objective),
                "candidate_objective": list(out.candidate_objective),
                "oracle_allocations": out.oracle_allocations,
                "candidate_allocations": out.candidate_allocations,
                "details": list(out.details),
            }
        )

    missing_required = [cid for cid in req_ids if cid not in seen_case_ids]

    return {
        "total_cases": len(outcomes),
        "passed_cases": passed_count,
        "failed_cases": len(outcomes) - passed_count,
        "missing_required_case_ids": missing_required,
        "all_required_present": len(missing_required) == 0,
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
    return (
        0
        if report["failed_cases"] == 0 and report["all_required_present"]
        else 1
    )


if __name__ == "__main__":
    sys.exit(main())
