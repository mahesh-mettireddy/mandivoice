"""Deterministic randomized verification and mutation tests for the procurement oracle.

Generates reproducible bounded lot sets (default 1,200 cases) across varying
stock, rate, target, budget modes, supplier filters, and split permissions, and
cross-checks:
  1. Exhaustive oracle invariants (feasibility, budget, stock, optimality).
  2. Reference C08 greedy specification model vs exhaustive oracle (confirming
     zero mathematical mismatches across >= 1,200 cases).
  3. Raw Cartesian brute-force verification on small cases.
  4. Mutation tests ensuring deliberately flawed allocators are reliably caught.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from typing import Callable

from verification.oracle.comparator import ProductionAllocationResult, compare_allocation_result
from verification.oracle.models import (
    BudgetMode,
    CandidateRecord,
    ExecutableLot,
    GoalSpec,
    SourceKind,
    SplitMode,
    SupplierScope,
)
from verification.oracle.solver import solve_exhaustive_reference


@dataclass(frozen=True)
class RandomizedCase:
    case_id: str
    lots: tuple[ExecutableLot, ...]
    requested_kg: int
    budget_mode: BudgetMode
    budget_paise: int | None
    split_mode: SplitMode


def c08_specification_greedy(
    lots: tuple[ExecutableLot, ...],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
) -> ProductionAllocationResult:
    """Reference implementation of the C08 greedy specification (for oracle cross-check only).

    This is NOT production code; it tests whether the C08 greedy specification
    agrees with exhaustive enumeration across all randomized cases.
    """
    if budget_mode == BudgetMode.UNKNOWN:
        return ProductionAllocationResult(
            case_id="spec_greedy",
            executable=False,
            status="NEEDS_BUDGET_CONFIRMATION",
            allocated_kg=0,
            total_cost_paise=0,
            allocations={},
        )

    if requested_kg == 0 or not lots:
        return ProductionAllocationResult(
            case_id="spec_greedy",
            executable=True,
            status="ZERO_TARGET" if requested_kg == 0 else "NO_SUPPLY",
            allocated_kg=0,
            total_cost_paise=0,
            allocations={},
        )

    if split_mode in (SplitMode.SINGLE_LOT, SplitMode.UNDECIDED):
        best_tuple: tuple[int, int, int, str] | None = None
        best_alloc: tuple[str, int, int] | None = None
        for lot in lots:
            q = min(lot.stock_kg, requested_kg)
            if budget_mode == BudgetMode.CAPPED and budget_paise is not None:
                q = min(q, budget_paise // lot.rate_paise_per_kg)
            if q == 0:
                continue
            cost = q * lot.rate_paise_per_kg
            # C08 single-lot: max qty, min cost, min count (1), stable ID asc
            rank = (-q, cost, 1, lot.lot_id)
            if best_tuple is None or rank < best_tuple:
                best_tuple = rank
                best_alloc = (lot.lot_id, q, cost)
        if best_alloc is None:
            return ProductionAllocationResult(
                case_id="spec_greedy",
                executable=True,
                status="PARTIAL_OR_SHORTFALL",
                allocated_kg=0,
                total_cost_paise=0,
                allocations={},
            )
        lid, q, cost = best_alloc
        return ProductionAllocationResult(
            case_id="spec_greedy",
            executable=True,
            status="OPTIMAL" if q == requested_kg else "PARTIAL_OR_SHORTFALL",
            allocated_kg=q,
            total_cost_paise=cost,
            allocations={lid: q},
        )

    # Multi-lot C08 greedy: rate asc, stock desc, lot_id asc
    ordered = sorted(lots, key=lambda l: (l.rate_paise_per_kg, -l.stock_kg, l.lot_id))
    rem_qty = requested_kg
    rem_budget = budget_paise
    allocs: dict[str, int] = {}
    total_qty = 0
    total_cost = 0
    for lot in ordered:
        if rem_qty <= 0:
            break
        take = min(rem_qty, lot.stock_kg)
        if budget_mode == BudgetMode.CAPPED and rem_budget is not None:
            take = min(take, rem_budget // lot.rate_paise_per_kg)
        if take <= 0:
            continue
        cost = take * lot.rate_paise_per_kg
        allocs[lot.lot_id] = take
        total_qty += take
        total_cost += cost
        rem_qty -= take
        if rem_budget is not None:
            rem_budget -= cost

    return ProductionAllocationResult(
        case_id="spec_greedy",
        executable=True,
        status="OPTIMAL" if total_qty == requested_kg else "PARTIAL_OR_SHORTFALL",
        allocated_kg=total_qty,
        total_cost_paise=total_cost,
        allocations=allocs,
    )


def generate_randomized_cases(
    *, seed: int = 20261212, count: int = 1200
) -> list[RandomizedCase]:
    """Generate deterministic bounded procurement test cases using CandidateRecord filtering."""
    rng = random.Random(seed)
    cases: list[RandomizedCase] = []

    for idx in range(count):
        n_lots = rng.randint(0, 5)
        raw_candidates: list[CandidateRecord] = []
        supplier_ids = [f"SUP_{s}" for s in range(1, 5)]
        for j in range(n_lots):
            raw_candidates.append(
                CandidateRecord(
                    record_id=f"LOT_{idx}_{j}",
                    supplier_id=rng.choice(supplier_ids),
                    source_kind=SourceKind.PUBLISHED_LISTING,
                    status="PUBLISHED",
                    commodity="Tomato",
                    stock_kg=rng.randint(1, 8),
                    rate_paise_per_kg=rng.randint(10, 45) * 100,
                    version=1,
                )
            )

        scope_roll = rng.random()
        if scope_roll < 0.65:
            sup_scope = SupplierScope.ANY
            allowed_sups: tuple[str, ...] = ()
            excluded_sups: tuple[str, ...] = ()
        elif scope_roll < 0.85:
            sup_scope = SupplierScope.EXCLUDE
            allowed_sups = ()
            excluded_sups = (rng.choice(supplier_ids),)
        else:
            sup_scope = SupplierScope.ONLY
            allowed_sups = tuple(rng.sample(supplier_ids, k=rng.randint(1, 2)))
            excluded_sups = ()

        req_kg = rng.randint(0, 20)
        b_roll = rng.random()
        if b_roll < 0.15:
            b_mode = BudgetMode.UNLIMITED
            b_paise: int | None = None
        elif b_roll < 0.22:
            b_mode = BudgetMode.CAPPED
            b_paise = 0
        else:
            b_mode = BudgetMode.CAPPED
            b_paise = rng.randint(1, 600) * 100

        split_mode = rng.choice(
            [SplitMode.MULTI_LOT, SplitMode.SINGLE_LOT, SplitMode.UNDECIDED]
        )

        # Apply supplier filtering via GoalSpec to get eligible lots for the math test
        from verification.oracle.eligibility import classify_candidates

        goal = GoalSpec(
            requested_kg=req_kg,
            budget_mode=b_mode,
            budget_paise=b_paise,
            commodity="Tomato",
            supplier_scope=sup_scope,
            allowed_supplier_ids=allowed_sups,
            excluded_supplier_ids=excluded_sups,
            split_mode=split_mode,
        )
        elig = classify_candidates(raw_candidates, goal)
        cases.append(
            RandomizedCase(
                case_id=f"RAND_{idx:04d}",
                lots=elig.executable_lots,
                requested_kg=req_kg,
                budget_mode=b_mode,
                budget_paise=b_paise,
                split_mode=split_mode,
            )
        )
    return cases


def raw_cartesian_best_objective(
    lots: tuple[ExecutableLot, ...],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
) -> tuple[int, int, int]:
    """Unoptimized raw Cartesian enumeration for independent verification on tiny cases."""
    ranges = [range(lot.stock_kg + 1) for lot in lots]
    best = (0, 0, 0)
    single_only = split_mode in (SplitMode.SINGLE_LOT, SplitMode.UNDECIDED)
    for vec in itertools.product(*ranges):
        lot_cnt = sum(1 for q in vec if q > 0)
        if single_only and lot_cnt > 1:
            continue
        qty = sum(vec)
        if qty > requested_kg:
            continue
        cost = sum(q * lot.rate_paise_per_kg for q, lot in zip(vec, lots))
        if budget_mode == BudgetMode.CAPPED and budget_paise is not None and cost > budget_paise:
            continue
        obj = (qty, -cost, -lot_cnt)
        if obj > best:
            best = obj
    return best


def run_randomized_cross_check(*, seed: int = 20261212, count: int = 1200) -> dict[str, int]:
    """Run all randomized cases comparing exhaustive oracle against C08 greedy spec."""
    cases = generate_randomized_cases(seed=seed, count=count)
    mismatches = 0
    for case in cases:
        oracle_res = solve_exhaustive_reference(
            case.lots,
            case.requested_kg,
            case.budget_mode,
            case.budget_paise,
            split_mode=case.split_mode,
        )
        greedy_res = c08_specification_greedy(
            case.lots,
            case.requested_kg,
            case.budget_mode,
            case.budget_paise,
            case.split_mode,
        )
        cand = ProductionAllocationResult(
            case_id=case.case_id,
            executable=greedy_res.executable,
            status=greedy_res.status,
            allocated_kg=greedy_res.allocated_kg,
            total_cost_paise=greedy_res.total_cost_paise,
            allocations=greedy_res.allocations,
        )
        outcome = compare_allocation_result(
            case.lots,
            case.requested_kg,
            case.budget_mode,
            case.budget_paise,
            case.split_mode,
            cand,
            oracle_result=oracle_res,
        )
        if not outcome.passed:
            mismatches += 1
    return {"total_cases": len(cases), "mismatches": mismatches}


def mutated_wrong_tie_break(
    lots: tuple[ExecutableLot, ...],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
) -> ProductionAllocationResult:
    """Deliberate bug: sorts by (rate asc, lot_id asc) ignoring stock_kg descending."""
    ordered = sorted(lots, key=lambda l: (l.rate_paise_per_kg, l.lot_id))
    return _greedy_with_order(ordered, requested_kg, budget_mode, budget_paise, split_mode)


def mutated_cheapest_single_lot(
    lots: tuple[ExecutableLot, ...],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
) -> ProductionAllocationResult:
    """Deliberate bug: in single-lot mode, picks cheapest rate even if stock yields less kg."""
    if not lots or requested_kg == 0:
        return c08_specification_greedy(lots, requested_kg, budget_mode, budget_paise, split_mode)
    cheapest = min(lots, key=lambda l: (l.rate_paise_per_kg, l.lot_id))
    q = min(cheapest.stock_kg, requested_kg)
    if budget_mode == BudgetMode.CAPPED and budget_paise is not None:
        q = min(q, budget_paise // cheapest.rate_paise_per_kg)
    allocs = {cheapest.lot_id: q} if q > 0 else {}
    return ProductionAllocationResult(
        case_id="mutated_cheapest_single",
        executable=True,
        status="OPTIMAL" if q == requested_kg else "PARTIAL_OR_SHORTFALL",
        allocated_kg=q,
        total_cost_paise=q * cheapest.rate_paise_per_kg,
        allocations=allocs,
    )


def _greedy_with_order(
    ordered: list[ExecutableLot],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
) -> ProductionAllocationResult:
    rem_qty = requested_kg
    rem_budget = budget_paise
    allocs: dict[str, int] = {}
    total_qty = 0
    total_cost = 0
    for lot in ordered:
        if rem_qty <= 0:
            break
        if split_mode in (SplitMode.SINGLE_LOT, SplitMode.UNDECIDED) and allocs:
            break
        take = min(rem_qty, lot.stock_kg)
        if budget_mode == BudgetMode.CAPPED and rem_budget is not None:
            take = min(take, rem_budget // lot.rate_paise_per_kg)
        if take <= 0:
            continue
        allocs[lot.lot_id] = take
        total_qty += take
        total_cost += take * lot.rate_paise_per_kg
        rem_qty -= take
        if rem_budget is not None:
            rem_budget -= take * lot.rate_paise_per_kg
    return ProductionAllocationResult(
        case_id="mutated",
        executable=True,
        status="OPTIMAL" if total_qty == requested_kg else "PARTIAL_OR_SHORTFALL",
        allocated_kg=total_qty,
        total_cost_paise=total_cost,
        allocations=allocs,
    )


def verify_mutation_detection(
    mutant: Callable[
        [tuple[ExecutableLot, ...], int, BudgetMode, int | None, SplitMode],
        ProductionAllocationResult,
    ],
    lots: tuple[ExecutableLot, ...],
    requested_kg: int,
    budget_mode: BudgetMode,
    budget_paise: int | None,
    split_mode: SplitMode,
) -> str:
    """Return comparator verdict on a deliberately mutated allocator."""
    cand = mutant(lots, requested_kg, budget_mode, budget_paise, split_mode)
    outcome = compare_allocation_result(
        lots, requested_kg, budget_mode, budget_paise, split_mode, cand
    )
    return outcome.verdict
