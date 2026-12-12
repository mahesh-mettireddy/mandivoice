"""Mandatory frozen golden fixtures (C08/G05) and scenario fixtures.

All fixtures below are explicitly fictional reference scenarios expressed in
exact integer paise and whole kilograms.
"""

from __future__ import annotations

from dataclasses import dataclass

from verification.oracle.models import (
    BudgetMode,
    CandidateRecord,
    GoalSpec,
    SourceKind,
    SplitMode,
    SupplierScope,
)


@dataclass(frozen=True)
class GoldenFixture:
    fixture_id: str
    description: str
    candidates: tuple[CandidateRecord, ...]
    goal: GoalSpec
    expected_allocated_kg: int
    expected_total_cost_paise: int
    expected_allocations: dict[str, int]
    expected_shortfall_kg: int
    expected_unused_budget_paise: int | None
    expected_physical_shortfall_kg: int
    expected_budget_shortfall_kg: int
    expected_additional_budget_for_full_paise: int | None
    expected_additional_budget_completes_goal: bool


def _lot(lot_id: str, supplier_id: str, stock_kg: int, rupees_per_kg: int) -> CandidateRecord:
    return CandidateRecord(
        record_id=lot_id,
        supplier_id=supplier_id,
        source_kind=SourceKind.PUBLISHED_LISTING,
        status="PUBLISHED",
        commodity="Tomato",
        variety="Local",
        grade="A",
        grade_verified=False,
        locality="Hyderabad",
        pickup_supported=True,
        stock_kg=stock_kg,
        rate_paise_per_kg=rupees_per_kg * 100,
        version=1,
    )


def get_golden_fixtures() -> dict[str, GoldenFixture]:
    """Return the four mandatory C08/G05 golden reference fixtures A, B, C, D."""
    base_a = _lot("LOT_A", "SUP_A", 300, 25)
    base_b = _lot("LOT_B", "SUP_B", 200, 26)
    base_c = _lot("LOT_C", "SUP_C", 200, 27)
    small_c = _lot("LOT_C", "SUP_C", 100, 27)

    fixture_a = GoldenFixture(
        fixture_id="GOLDEN_A",
        description="A:300@25, B:200@26, C:200@27, goal=500kg, budget=13000 INR",
        candidates=(base_a, base_b, base_c),
        goal=GoalSpec(
            requested_kg=500,
            budget_mode=BudgetMode.CAPPED,
            budget_paise=13_000 * 100,
            commodity="Tomato",
            split_mode=SplitMode.MULTI_LOT,
        ),
        expected_allocated_kg=500,
        expected_total_cost_paise=12_700 * 100,
        expected_allocations={"LOT_A": 300, "LOT_B": 200},
        expected_shortfall_kg=0,
        expected_unused_budget_paise=300 * 100,
        expected_physical_shortfall_kg=0,
        expected_budget_shortfall_kg=0,
        expected_additional_budget_for_full_paise=0,
        expected_additional_budget_completes_goal=True,
    )

    fixture_b = GoldenFixture(
        fixture_id="GOLDEN_B",
        description="Fixture A with SUP_B excluded -> A:300@25 + C:200@27 = 12900 INR",
        candidates=(base_a, base_b, base_c),
        goal=GoalSpec(
            requested_kg=500,
            budget_mode=BudgetMode.CAPPED,
            budget_paise=13_000 * 100,
            commodity="Tomato",
            supplier_scope=SupplierScope.EXCLUDE,
            excluded_supplier_ids=("SUP_B",),
            split_mode=SplitMode.MULTI_LOT,
        ),
        expected_allocated_kg=500,
        expected_total_cost_paise=12_900 * 100,
        expected_allocations={"LOT_A": 300, "LOT_C": 200},
        expected_shortfall_kg=0,
        expected_unused_budget_paise=100 * 100,
        expected_physical_shortfall_kg=0,
        expected_budget_shortfall_kg=0,
        expected_additional_budget_for_full_paise=0,
        expected_additional_budget_completes_goal=True,
    )

    fixture_c = GoldenFixture(
        fixture_id="GOLDEN_C",
        description="Exclude SUP_B and revise budget to 12800 INR -> A:300 + C:196 = 496kg, 12792 INR, shortfall 4kg, unused 8 INR, extra needed 100 INR (not 108)",
        candidates=(base_a, base_b, base_c),
        goal=GoalSpec(
            requested_kg=500,
            budget_mode=BudgetMode.CAPPED,
            budget_paise=12_800 * 100,
            commodity="Tomato",
            supplier_scope=SupplierScope.EXCLUDE,
            excluded_supplier_ids=("SUP_B",),
            split_mode=SplitMode.MULTI_LOT,
        ),
        expected_allocated_kg=496,
        expected_total_cost_paise=12_792 * 100,
        expected_allocations={"LOT_A": 300, "LOT_C": 196},
        expected_shortfall_kg=4,
        expected_unused_budget_paise=8 * 100,
        expected_physical_shortfall_kg=0,
        expected_budget_shortfall_kg=4,
        expected_additional_budget_for_full_paise=100 * 100,
        expected_additional_budget_completes_goal=True,
    )

    fixture_d = GoldenFixture(
        fixture_id="GOLDEN_D",
        description="A:300@25, C:100@27, goal=500kg, budget=9000 INR -> 355kg for 8985 INR, 100kg physical shortfall + 45kg budget shortfall = 145kg total",
        candidates=(base_a, small_c),
        goal=GoalSpec(
            requested_kg=500,
            budget_mode=BudgetMode.CAPPED,
            budget_paise=9_000 * 100,
            commodity="Tomato",
            split_mode=SplitMode.MULTI_LOT,
        ),
        expected_allocated_kg=355,
        expected_total_cost_paise=8_985 * 100,
        expected_allocations={"LOT_A": 300, "LOT_C": 55},
        expected_shortfall_kg=145,
        expected_unused_budget_paise=15 * 100,
        expected_physical_shortfall_kg=100,
        expected_budget_shortfall_kg=45,
        expected_additional_budget_for_full_paise=None,
        expected_additional_budget_completes_goal=False,
    )

    return {
        fixture_a.fixture_id: fixture_a,
        fixture_b.fixture_id: fixture_b,
        fixture_c.fixture_id: fixture_c,
        fixture_d.fixture_id: fixture_d,
    }
