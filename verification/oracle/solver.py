"""Independent exhaustive reference solver for MandiVoice procurement (C08/G05).

This solver intentionally does NOT implement the production greedy algorithm.
Instead, it enumerates feasible whole-kilogram integer allocations within explicit
search bounds to establish ground-truth optimality under the C08 objective hierarchy:
  1. Maximize allocated_kg <= requested_kg
  2. Minimize total_cost_paise for that allocated_kg
  3. Minimize number of selected lots
  4. Apply exact frozen canonical tie-breaking:
     - MULTI_LOT: prioritize lots ordered by (rate_paise_per_kg asc, stock_kg desc, lot_id asc)
     - SINGLE_LOT / UNDECIDED: lexicographically prefer lot_id asc
"""

from __future__ import annotations

from typing import Sequence

from verification.oracle.eligibility import classify_candidates
from verification.oracle.models import (
    DEFAULT_MAX_CANDIDATES,
    DEFAULT_MAX_EXHAUSTIVE_STATES,
    MAX_MONEY_PAISE,
    MAX_QTY_KG,
    BudgetMode,
    CandidateRecord,
    ExecutableLot,
    GoalSpec,
    OraclePlanResult,
    OracleValidationError,
    QuoteLot,
    SearchBoundExceededError,
    SelectedAllocation,
    SplitMode,
    check_money_product,
    require_strict_int,
)


def _validate_lots(lots: Sequence[ExecutableLot]) -> tuple[ExecutableLot, ...]:
    seen_ids: set[str] = set()
    validated: list[ExecutableLot] = []
    for lot in lots:
        if not isinstance(lot, ExecutableLot):
            raise OracleValidationError(
                f"Expected ExecutableLot, got {type(lot).__name__}"
            )
        if lot.lot_id in seen_ids:
            raise OracleValidationError(f"Duplicate lot_id in solver input: {lot.lot_id!r}")
        seen_ids.add(lot.lot_id)
        validated.append(lot)
    return tuple(validated)


def _validate_budget(budget_mode: BudgetMode, budget_paise: int | None) -> int | None:
    if not isinstance(budget_mode, BudgetMode):
        raise OracleValidationError(f"Invalid budget_mode: {budget_mode!r}")
    if budget_mode == BudgetMode.CAPPED:
        if budget_paise is None:
            raise OracleValidationError("budget_paise is required when budget_mode is CAPPED")
        return require_strict_int(
            budget_paise, "budget_paise", min_value=0, max_value=MAX_MONEY_PAISE
        )
    if budget_paise is not None:
        raise OracleValidationError(
            f"budget_paise must be None when budget_mode is {budget_mode.value}"
        )
    return None


def solve_exhaustive_reference(
    lots: Sequence[ExecutableLot],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None = None,
    *,
    split_mode: SplitMode = SplitMode.MULTI_LOT,
    max_states: int = DEFAULT_MAX_EXHAUSTIVE_STATES,
    bounded_subset: bool = False,
) -> OraclePlanResult:
    """Solve deterministic whole-kg procurement independently via bounded exhaustive search."""
    validated_lots = _validate_lots(lots)
    req_kg = require_strict_int(requested_kg, "requested_kg", min_value=0, max_value=MAX_QTY_KG)
    cap_paise = _validate_budget(budget_mode, budget_paise)
    if not isinstance(split_mode, SplitMode):
        raise OracleValidationError(f"Invalid split_mode: {split_mode!r}")
    require_strict_int(max_states, "max_states", min_value=1)

    considered_ids = tuple(lot.lot_id for lot in validated_lots)
    requires_split_confirm = split_mode == SplitMode.UNDECIDED
    effective_single_lot = split_mode in (SplitMode.SINGLE_LOT, SplitMode.UNDECIDED)
    limitations: list[str] = []
    if bounded_subset:
        limitations.append(
            "Candidate pool exceeded configured bound; solution covers bounded subset only."
        )
    if requires_split_confirm:
        limitations.append(
            "Split permission is UNDECIDED; computed single-lot baseline only until user allows multiple lots."
        )

    # UNKNOWN budget is never interpreted as UNLIMITED.
    if budget_mode == BudgetMode.UNKNOWN:
        limitations.append(
            "Budget mode is UNKNOWN; no budget-verified executable plan can be generated without budget confirmation."
        )
        return OraclePlanResult(
            status="NEEDS_BUDGET_CONFIRMATION",
            executable=False,
            requested_kg=req_kg,
            budget_mode=budget_mode,
            budget_paise=None,
            split_mode=split_mode,
            allocated_kg=0,
            total_cost_paise=0,
            lot_count=0,
            shortfall_kg=req_kg,
            unused_budget_paise=None,
            allocations=(),
            considered_lot_ids=considered_ids,
            equally_optimal_count=0,
            canonical_tie_rule="NONE_BUDGET_UNKNOWN",
            explored_states=0,
            requires_split_confirmation=requires_split_confirm,
            requires_partial_consent=False,
            bounded_subset=bounded_subset,
            globally_optimal_claimed=not bounded_subset,
            limitations=tuple(limitations),
        )

    if req_kg == 0:
        return OraclePlanResult(
            status="ZERO_TARGET",
            executable=True,
            requested_kg=0,
            budget_mode=budget_mode,
            budget_paise=cap_paise,
            split_mode=split_mode,
            allocated_kg=0,
            total_cost_paise=0,
            lot_count=0,
            shortfall_kg=0,
            unused_budget_paise=cap_paise,
            allocations=(),
            considered_lot_ids=considered_ids,
            equally_optimal_count=1,
            canonical_tie_rule="TRIVIAL_ZERO_TARGET",
            explored_states=1,
            requires_split_confirmation=requires_split_confirm,
            requires_partial_consent=False,
            bounded_subset=bounded_subset,
            globally_optimal_claimed=not bounded_subset,
            limitations=tuple(limitations),
        )

    if not validated_lots:
        return OraclePlanResult(
            status="NO_SUPPLY",
            executable=True,
            requested_kg=req_kg,
            budget_mode=budget_mode,
            budget_paise=cap_paise,
            split_mode=split_mode,
            allocated_kg=0,
            total_cost_paise=0,
            lot_count=0,
            shortfall_kg=req_kg,
            unused_budget_paise=cap_paise,
            allocations=(),
            considered_lot_ids=considered_ids,
            equally_optimal_count=1,
            canonical_tie_rule="NO_ELIGIBLE_SUPPLY",
            explored_states=0,
            requires_split_confirmation=requires_split_confirm,
            requires_partial_consent=False,
            bounded_subset=bounded_subset,
            globally_optimal_claimed=not bounded_subset,
            limitations=tuple(limitations),
        )

    n = len(validated_lots)
    explored = 0

    if effective_single_lot:
        # Exhaustive evaluation of each eligible lot individually.
        # For a single lot i with rate > 0, taking q_i = min(stock_i, req_kg, floor(cap/rate_i))
        # strictly dominates all smaller positive q_i on Objective 1 (max qty).
        best_obj = (0, 0, 0)  # (qty, -cost, -lot_count)
        best_qty_vec = [0] * n
        best_lot_id: str | None = None
        tie_count = 1  # empty allocation (0, 0, 0) initially

        for idx, lot in enumerate(validated_lots):
            explored += 1
            if explored > max_states:
                raise SearchBoundExceededError(
                    f"Single-lot search exceeded max_states={max_states}"
                )
            max_q = min(lot.stock_kg, req_kg)
            if cap_paise is not None:
                max_q = min(max_q, cap_paise // lot.rate_paise_per_kg)
            if max_q == 0:
                continue
            cost = check_money_product(max_q, lot.rate_paise_per_kg, "single_lot_cost")
            obj = (max_q, -cost, -1)
            if obj > best_obj:
                best_obj = obj
                best_qty_vec = [0] * n
                best_qty_vec[idx] = max_q
                best_lot_id = lot.lot_id
                tie_count = 1
            elif obj == best_obj:
                tie_count += 1
                # C08 single-lot tie-break: lexicographically smallest stable lot_id
                if best_lot_id is None or lot.lot_id < best_lot_id:
                    best_qty_vec = [0] * n
                    best_qty_vec[idx] = max_q
                    best_lot_id = lot.lot_id

        alloc_vec = best_qty_vec
        tie_rule = "SINGLE_LOT_MAX_QTY_MIN_COST_MIN_COUNT_STABLE_ID_ASC"
    else:
        # Exhaustive multi-lot enumeration over feasible integer allocations (q_0..q_{n-1}).
        # Canonical lot preference order for breaking exact mathematical ties (C08):
        # (rate asc, stock desc, lot_id asc).
        priority_indices = sorted(
            range(n),
            key=lambda i: (
                validated_lots[i].rate_paise_per_kg,
                -validated_lots[i].stock_kg,
                validated_lots[i].lot_id,
            ),
        )

        best_obj = (-1, 0, 0)  # (qty, -cost, -lot_count)
        best_vec = [0] * n
        best_priority_key: tuple[int, ...] = ()
        tie_count = 0
        current = [0] * n

        def dfs(idx: int, cur_qty: int, cur_cost: int, cur_lots: int) -> None:
            nonlocal explored, best_obj, best_vec, best_priority_key, tie_count

            if idx == n - 1:
                explored += 1
                if explored > max_states:
                    raise SearchBoundExceededError(
                        f"Exhaustive multi-lot search exceeded max_states={max_states}"
                    )
                lot = validated_lots[idx]
                rem_qty = req_kg - cur_qty
                q_last = min(lot.stock_kg, rem_qty)
                if cap_paise is not None:
                    q_last = min(q_last, (cap_paise - cur_cost) // lot.rate_paise_per_kg)

                current[idx] = q_last
                total_qty = cur_qty + q_last
                total_cost = cur_cost + (
                    q_last * lot.rate_paise_per_kg if q_last > 0 else 0
                )
                if total_cost > MAX_MONEY_PAISE:
                    raise OracleValidationError("Total cost exceeds MAX_MONEY_PAISE")
                total_lots = cur_lots + (1 if q_last > 0 else 0)
                obj = (total_qty, -total_cost, -total_lots)
                p_key = tuple(current[p] for p in priority_indices)

                if obj > best_obj:
                    best_obj = obj
                    best_vec = current.copy()
                    best_priority_key = p_key
                    tie_count = 1
                elif obj == best_obj:
                    tie_count += 1
                    if p_key > best_priority_key:
                        best_vec = current.copy()
                        best_priority_key = p_key
                return

            lot = validated_lots[idx]
            rem_qty = req_kg - cur_qty
            max_q = min(lot.stock_kg, rem_qty)
            if cap_paise is not None:
                max_q = min(max_q, (cap_paise - cur_cost) // lot.rate_paise_per_kg)

            rate = lot.rate_paise_per_kg
            for q in range(0, max_q + 1):
                explored += 1
                if explored > max_states:
                    raise SearchBoundExceededError(
                        f"Exhaustive multi-lot search exceeded max_states={max_states}"
                    )
                current[idx] = q
                dfs(
                    idx + 1,
                    cur_qty + q,
                    cur_cost + q * rate,
                    cur_lots + (1 if q > 0 else 0),
                )
            current[idx] = 0

        dfs(0, 0, 0, 0)
        alloc_vec = best_vec
        tie_rule = "MULTI_LOT_C08_RATE_ASC_STOCK_DESC_ID_ASC"

    selected: list[SelectedAllocation] = []
    allocated_kg = 0
    total_cost = 0
    for idx, q in enumerate(alloc_vec):
        if q <= 0:
            continue
        lot = validated_lots[idx]
        line_cost = check_money_product(q, lot.rate_paise_per_kg, f"{lot.lot_id}.line_cost")
        allocated_kg += q
        total_cost += line_cost
        selected.append(
            SelectedAllocation(
                lot_id=lot.lot_id,
                supplier_id=lot.supplier_id,
                allocated_kg=q,
                rate_paise_per_kg=lot.rate_paise_per_kg,
                line_cost_paise=line_cost,
                version=lot.version,
            )
        )

    # Order selected allocations deterministically by canonical priority for stable output.
    if effective_single_lot:
        selected.sort(key=lambda a: a.lot_id)
    else:
        stock_by_id = {lot.lot_id: lot.stock_kg for lot in validated_lots}
        selected.sort(
            key=lambda a: (a.rate_paise_per_kg, -stock_by_id[a.lot_id], a.lot_id)
        )

    if total_cost > MAX_MONEY_PAISE:
        raise OracleValidationError("Total cost exceeds C03 MAX_MONEY_PAISE")

    shortfall_kg = req_kg - allocated_kg
    unused_budget = (cap_paise - total_cost) if cap_paise is not None else None
    status = "OPTIMAL" if shortfall_kg == 0 else "PARTIAL_OR_SHORTFALL"
    requires_partial = any(
        item.allocated_kg < req_kg for item in selected
    )

    return OraclePlanResult(
        status=status,
        executable=True,
        requested_kg=req_kg,
        budget_mode=budget_mode,
        budget_paise=cap_paise,
        split_mode=split_mode,
        allocated_kg=allocated_kg,
        total_cost_paise=total_cost,
        lot_count=len(selected),
        shortfall_kg=shortfall_kg,
        unused_budget_paise=unused_budget,
        allocations=tuple(selected),
        considered_lot_ids=considered_ids,
        equally_optimal_count=tie_count,
        canonical_tie_rule=tie_rule,
        explored_states=explored,
        requires_split_confirmation=requires_split_confirm,
        requires_partial_consent=requires_partial,
        bounded_subset=bounded_subset,
        globally_optimal_claimed=not bounded_subset,
        limitations=tuple(limitations),
    )


def plan_procurement(
    candidates: Sequence[CandidateRecord],
    goal: GoalSpec,
    *,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    max_states: int = DEFAULT_MAX_EXHAUSTIVE_STATES,
) -> OraclePlanResult:
    """Classify candidates against goal and run the independent exhaustive reference oracle."""
    eligibility = classify_candidates(
        list(candidates),
        goal,
        max_candidates=max_candidates,
    )
    return solve_exhaustive_reference(
        eligibility.executable_lots,
        goal.requested_kg,
        goal.budget_mode,
        goal.budget_paise,
        split_mode=goal.split_mode,
        max_states=max_states,
        bounded_subset=eligibility.candidate_bound_exceeded,
    )


def plan_quotes(
    quote_lots: Sequence[QuoteLot],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None = None,
    *,
    split_mode: SplitMode = SplitMode.MULTI_LOT,
    max_states: int = DEFAULT_MAX_EXHAUSTIVE_STATES,
) -> OraclePlanResult:
    """Run identical arithmetic on confirmed private QuoteLots; never executable as offers."""
    seen_ids: set[str] = set()
    internal_lots: list[ExecutableLot] = []
    for q in quote_lots:
        if not isinstance(q, QuoteLot):
            raise OracleValidationError(f"Expected QuoteLot, got {type(q).__name__}")
        if q.quote_row_id in seen_ids:
            raise OracleValidationError(f"Duplicate quote_row_id: {q.quote_row_id!r}")
        seen_ids.add(q.quote_row_id)
        if not q.confirmed:
            continue
        # Convert strictly inside isolated private planner without leaking to marketplace
        internal_lots.append(
            ExecutableLot(
                lot_id=q.quote_row_id,
                supplier_id=q.supplier_label,
                stock_kg=q.stock_kg,
                rate_paise_per_kg=q.rate_paise_per_kg,
                version=q.version,
            )
        )

    res = solve_exhaustive_reference(
        internal_lots,
        requested_kg,
        budget_mode,
        budget_paise,
        split_mode=split_mode,
        max_states=max_states,
    )
    # Private quote plan is explicitly non-executable on marketplace.
    return OraclePlanResult(
        status=res.status,
        executable=False,
        requested_kg=res.requested_kg,
        budget_mode=res.budget_mode,
        budget_paise=res.budget_paise,
        split_mode=res.split_mode,
        allocated_kg=res.allocated_kg,
        total_cost_paise=res.total_cost_paise,
        lot_count=res.lot_count,
        shortfall_kg=res.shortfall_kg,
        unused_budget_paise=res.unused_budget_paise,
        allocations=res.allocations,
        considered_lot_ids=res.considered_lot_ids,
        equally_optimal_count=res.equally_optimal_count,
        canonical_tie_rule=res.canonical_tie_rule,
        explored_states=res.explored_states,
        requires_split_confirmation=res.requires_split_confirmation,
        requires_partial_consent=False,
        bounded_subset=res.bounded_subset,
        globally_optimal_claimed=res.globally_optimal_claimed,
        limitations=res.limitations
        + ("Private quote plan only; never produces executable marketplace offers.",),
    )
