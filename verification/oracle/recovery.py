"""Pure read-only procurement recovery previews (C08/G05).

Never mutates the original GoalSpec or CandidateRecord list and never silently
relaxes constraints. Clearly separates physical supply shortfalls from budget
shortfalls and marks options as non-additive alternatives requiring explicit
user choice.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

from verification.oracle.eligibility import EligibilityBucket, ExclusionReason, classify_candidates
from verification.oracle.models import (
    DEFAULT_MAX_CANDIDATES,
    DEFAULT_MAX_EXHAUSTIVE_STATES,
    BudgetMode,
    CandidateRecord,
    GoalSpec,
    OraclePlanResult,
    SplitMode,
    SupplierScope,
)
from verification.oracle.solver import solve_exhaustive_reference


@dataclass(frozen=True)
class RecoveryOption:
    option_kind: str  # INCREASE_BUDGET_CAP, RESTORE_EXCLUDED_SUPPLIER, REDUCE_TARGET_QTY, ALLOW_MULTIPLE_LOTS
    description: str
    additional_budget_paise: int | None
    resulting_allocated_kg: int
    resulting_cost_paise: int
    resulting_shortfall_kg: int
    completes_original_goal: bool
    non_additive: bool = True


@dataclass(frozen=True)
class RecoveryPreview:
    current_plan: OraclePlanResult
    physical_available_kg: int
    physical_shortfall_kg: int
    budget_shortfall_kg: int
    total_shortfall_kg: int
    supply_bottleneck: bool
    additional_budget_completes_goal: bool
    additional_budget_for_full_paise: int | None
    additional_budget_for_max_available_paise: int | None
    uncapped_achievable_kg: int
    uncapped_cost_paise: int
    options: tuple[RecoveryOption, ...]
    limitations: tuple[str, ...]


def compute_recovery_preview(
    candidates: Sequence[CandidateRecord],
    goal: GoalSpec,
    *,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    max_states: int = DEFAULT_MAX_EXHAUSTIVE_STATES,
) -> RecoveryPreview:
    """Compute non-mutating recovery preview preserving all unchanged goal constraints."""
    eligibility = classify_candidates(
        list(candidates),
        goal,
        max_candidates=max_candidates,
    )
    lots = eligibility.executable_lots
    current_plan = solve_exhaustive_reference(
        lots,
        goal.requested_kg,
        goal.budget_mode,
        goal.budget_paise,
        split_mode=goal.split_mode,
        max_states=max_states,
        bounded_subset=eligibility.candidate_bound_exceeded,
    )

    if goal.split_mode == SplitMode.MULTI_LOT:
        physical_available_kg = sum(lot.stock_kg for lot in lots)
    else:
        physical_available_kg = max((lot.stock_kg for lot in lots), default=0)

    feasible_physical_kg = min(goal.requested_kg, physical_available_kg)
    physical_shortfall_kg = max(0, goal.requested_kg - physical_available_kg)

    if goal.budget_mode == BudgetMode.UNKNOWN:
        # Budget is unknown; do not fabricate a budget shortfall or unlimited plan.
        return RecoveryPreview(
            current_plan=current_plan,
            physical_available_kg=physical_available_kg,
            physical_shortfall_kg=physical_shortfall_kg,
            budget_shortfall_kg=0,
            total_shortfall_kg=goal.requested_kg,
            supply_bottleneck=physical_shortfall_kg > 0,
            additional_budget_completes_goal=False,
            additional_budget_for_full_paise=None,
            additional_budget_for_max_available_paise=None,
            uncapped_achievable_kg=0,
            uncapped_cost_paise=0,
            options=(),
            limitations=(
                "Budget mode is UNKNOWN; confirm budget cap or explicit uncapped mode before computing budget recovery.",
            ),
        )

    budget_shortfall_kg = max(0, feasible_physical_kg - current_plan.allocated_kg)
    total_shortfall_kg = goal.requested_kg - current_plan.allocated_kg

    uncapped_plan = solve_exhaustive_reference(
        lots,
        goal.requested_kg,
        BudgetMode.UNLIMITED,
        None,
        split_mode=goal.split_mode,
        max_states=max_states,
        bounded_subset=eligibility.candidate_bound_exceeded,
    )
    supply_bottleneck = uncapped_plan.allocated_kg < goal.requested_kg

    additional_full: int | None = None
    additional_max_avail: int | None = None
    completes_goal = False

    if goal.budget_mode == BudgetMode.CAPPED and goal.budget_paise is not None:
        raw_extra = max(0, uncapped_plan.total_cost_paise - goal.budget_paise)
        if not supply_bottleneck:
            additional_full = raw_extra
            additional_max_avail = raw_extra
            completes_goal = True
        else:
            # Never suggest increasing budget alone completes the full goal when physical supply is short.
            additional_full = None
            additional_max_avail = raw_extra if uncapped_plan.allocated_kg > current_plan.allocated_kg else None
            completes_goal = False

    options: list[RecoveryOption] = []
    limitations: list[str] = []

    if supply_bottleneck:
        limitations.append(
            f"Eligible physical supply ({physical_available_kg} kg) is below requested {goal.requested_kg} kg; increasing budget alone cannot fulfill the full goal."
        )

    # Option 1: Increase budget cap
    if (
        goal.budget_mode == BudgetMode.CAPPED
        and goal.budget_paise is not None
        and uncapped_plan.allocated_kg > current_plan.allocated_kg
    ):
        extra_needed = max(0, uncapped_plan.total_cost_paise - goal.budget_paise)
        desc = (
            f"Increase budget by {extra_needed} paise to fulfill full {goal.requested_kg} kg."
            if not supply_bottleneck
            else f"Increase budget by {extra_needed} paise to acquire max available {uncapped_plan.allocated_kg} kg (still {goal.requested_kg - uncapped_plan.allocated_kg} kg short of goal due to supply)."
        )
        options.append(
            RecoveryOption(
                option_kind="INCREASE_BUDGET_CAP",
                description=desc,
                additional_budget_paise=extra_needed,
                resulting_allocated_kg=uncapped_plan.allocated_kg,
                resulting_cost_paise=uncapped_plan.total_cost_paise,
                resulting_shortfall_kg=uncapped_plan.shortfall_kg,
                completes_original_goal=not supply_bottleneck,
            )
        )

    # Option 2: Restore excluded suppliers (preserving every other constraint)
    excluded_supplier_ids = sorted(
        {
            item.record.supplier_id
            for item in eligibility.excluded
            if item.bucket == EligibilityBucket.EXCLUDED
            and ExclusionReason.SUPPLIER_EXCLUDED.value in item.reasons
        }
    )
    if goal.supplier_scope == SupplierScope.EXCLUDE and excluded_supplier_ids:
        restored_goal = replace(
            goal,
            supplier_scope=SupplierScope.ANY,
            excluded_supplier_ids=(),
        )
        restored_elig = classify_candidates(
            list(candidates), restored_goal, max_candidates=max_candidates
        )
        restored_plan = solve_exhaustive_reference(
            restored_elig.executable_lots,
            restored_goal.requested_kg,
            restored_goal.budget_mode,
            restored_goal.budget_paise,
            split_mode=restored_goal.split_mode,
            max_states=max_states,
            bounded_subset=restored_elig.candidate_bound_exceeded,
        )
        if restored_plan.allocated_kg > current_plan.allocated_kg or (
            restored_plan.allocated_kg == current_plan.allocated_kg
            and restored_plan.total_cost_paise < current_plan.total_cost_paise
        ):
            options.append(
                RecoveryOption(
                    option_kind="RESTORE_EXCLUDED_SUPPLIER",
                    description=f"Restore excluded suppliers ({', '.join(excluded_supplier_ids)}) under current constraints.",
                    additional_budget_paise=0,
                    resulting_allocated_kg=restored_plan.allocated_kg,
                    resulting_cost_paise=restored_plan.total_cost_paise,
                    resulting_shortfall_kg=restored_plan.shortfall_kg,
                    completes_original_goal=restored_plan.shortfall_kg == 0,
                )
            )

    # Option 3: Allow multiple lots if currently restricted to single lot
    if goal.split_mode in (SplitMode.SINGLE_LOT, SplitMode.UNDECIDED):
        multi_plan = solve_exhaustive_reference(
            lots,
            goal.requested_kg,
            goal.budget_mode,
            goal.budget_paise,
            split_mode=SplitMode.MULTI_LOT,
            max_states=max_states,
            bounded_subset=eligibility.candidate_bound_exceeded,
        )
        if multi_plan.allocated_kg > current_plan.allocated_kg or (
            multi_plan.allocated_kg == current_plan.allocated_kg
            and multi_plan.total_cost_paise < current_plan.total_cost_paise
        ):
            options.append(
                RecoveryOption(
                    option_kind="ALLOW_MULTIPLE_LOTS",
                    description="Allow splitting across multiple eligible lots.",
                    additional_budget_paise=0,
                    resulting_allocated_kg=multi_plan.allocated_kg,
                    resulting_cost_paise=multi_plan.total_cost_paise,
                    resulting_shortfall_kg=multi_plan.shortfall_kg,
                    completes_original_goal=multi_plan.shortfall_kg == 0,
                )
            )

    # Option 4: Reduce requested quantity to achievable amount
    if current_plan.shortfall_kg > 0 and current_plan.allocated_kg > 0:
        options.append(
            RecoveryOption(
                option_kind="REDUCE_TARGET_QTY",
                description=f"Reduce requested quantity from {goal.requested_kg} kg to achievable {current_plan.allocated_kg} kg.",
                additional_budget_paise=0,
                resulting_allocated_kg=current_plan.allocated_kg,
                resulting_cost_paise=current_plan.total_cost_paise,
                resulting_shortfall_kg=0,
                completes_original_goal=False,
            )
        )

    return RecoveryPreview(
        current_plan=current_plan,
        physical_available_kg=physical_available_kg,
        physical_shortfall_kg=physical_shortfall_kg,
        budget_shortfall_kg=budget_shortfall_kg,
        total_shortfall_kg=total_shortfall_kg,
        supply_bottleneck=supply_bottleneck,
        additional_budget_completes_goal=completes_goal,
        additional_budget_for_full_paise=additional_full,
        additional_budget_for_max_available_paise=additional_max_avail,
        uncapped_achievable_kg=uncapped_plan.allocated_kg,
        uncapped_cost_paise=uncapped_plan.total_cost_paise,
        options=tuple(options),
        limitations=tuple(limitations),
    )
