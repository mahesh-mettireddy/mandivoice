"""Comprehensive unit, invariant, golden, recovery, randomized, and mutation tests for Module 1."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from verification.oracle import (
    MAX_MONEY_PAISE,
    MAX_QTY_KG,
    MAX_RATE_PAISE,
    BudgetMode,
    CandidateRecord,
    EligibilityBucket,
    ExclusionReason,
    ExecutableLot,
    GoalSpec,
    OracleValidationError,
    ProductionAllocationResult,
    QuoteLot,
    SearchBoundExceededError,
    SourceKind,
    SplitMode,
    SupplierScope,
    UnknownReason,
    classify_candidates,
    compare_allocation_result,
    compare_batch_payload,
    compute_recovery_preview,
    convert_qty_to_whole_kg,
    normalize_plan_status,
    parse_rupees_to_paise,
    plan_procurement,
    plan_quotes,
    solve_exhaustive_reference,
)
from verification.oracle.fixtures import get_golden_fixtures
from verification.oracle.randomized import (
    mutated_cheapest_single_lot,
    mutated_wrong_tie_break,
    raw_cartesian_best_objective,
    run_randomized_cross_check,
    verify_mutation_detection,
)


class TestNumericAndSchemaValidation(unittest.TestCase):
    def test_rejects_boolean_and_float_inputs(self) -> None:
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", True, 2500)  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", 10, False)  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", 10.5, 2500)  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", 10, 25.5)  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=True, budget_mode=BudgetMode.CAPPED, budget_paise=100)  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=10, budget_mode=BudgetMode.CAPPED, budget_paise=False)  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=10, budget_mode=BudgetMode.CAPPED, budget_paise=100.0)  # type: ignore[arg-type]

    def test_rejects_negative_zero_rate_and_overflow_bounds(self) -> None:
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", 0, 2500)
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", 10, 0)
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", -5, 2500)
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", MAX_QTY_KG + 1, 100)
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L1", "S1", 10, MAX_RATE_PAISE + 1)
        # Product overflow: 1_000_000 * 1_000_000 = 1e12 (allowed), +1 exceeds MAX_MONEY_PAISE
        ExecutableLot("L_BOUND", "S1", MAX_QTY_KG, MAX_RATE_PAISE)
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=10, budget_mode=BudgetMode.CAPPED, budget_paise=MAX_MONEY_PAISE + 1)
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=10, budget_mode=BudgetMode.CAPPED, budget_paise=-1)

    def test_rejects_duplicate_lot_ids_and_unsupported_units_or_packs(self) -> None:
        lot = ExecutableLot("L1", "S1", 10, 2500)
        with self.assertRaises(OracleValidationError):
            solve_exhaustive_reference([lot, lot], 10, BudgetMode.UNLIMITED)
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L2", "S1", 10, 2500, unit="bag")
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L3", "S1", 10, 2500, pack_type="FIXED_PACK")
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L4", "S1", 10, 2500, source_kind=SourceKind.MARKET_OBSERVATION)
        with self.assertRaises(OracleValidationError):
            ExecutableLot("L5", "S1", 10, 2500, source_kind=SourceKind.PRIVATE_QUOTE)

    def test_decimal_conversions_and_rounding_boundaries(self) -> None:
        self.assertEqual(parse_rupees_to_paise("25.50"), 2550)
        self.assertEqual(parse_rupees_to_paise("0.01"), 1)
        self.assertEqual(parse_rupees_to_paise(13000), 1300000)
        with self.assertRaises(OracleValidationError):
            parse_rupees_to_paise("25.555")
        with self.assertRaises(OracleValidationError):
            parse_rupees_to_paise(25.5)  # type: ignore[arg-type]

        self.assertEqual(convert_qty_to_whole_kg("2.5", "quintal"), 250)
        self.assertEqual(convert_qty_to_whole_kg("40", "kg"), 40)
        with self.assertRaises(OracleValidationError):
            convert_qty_to_whole_kg("2.5", "kg")
        with self.assertRaises(OracleValidationError):
            convert_qty_to_whole_kg("1", "bag")

    def test_budget_mode_pairing_validation(self) -> None:
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=10, budget_mode=BudgetMode.CAPPED, budget_paise=None)
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=10, budget_mode=BudgetMode.UNLIMITED, budget_paise=100)
        with self.assertRaises(OracleValidationError):
            GoalSpec(requested_kg=10, budget_mode=BudgetMode.UNKNOWN, budget_paise=100)


class TestGoldenFixtures(unittest.TestCase):
    def test_mandatory_golden_fixtures_a_b_c_d(self) -> None:
        fixtures = get_golden_fixtures()
        self.assertEqual(set(fixtures.keys()), {"GOLDEN_A", "GOLDEN_B", "GOLDEN_C", "GOLDEN_D"})

        for fid, fx in fixtures.items():
            with self.subTest(fixture=fid):
                plan = plan_procurement(fx.candidates, fx.goal)
                self.assertTrue(plan.executable)
                self.assertEqual(plan.allocated_kg, fx.expected_allocated_kg)
                self.assertEqual(plan.total_cost_paise, fx.expected_total_cost_paise)
                self.assertEqual(plan.allocation_map(), fx.expected_allocations)
                self.assertEqual(plan.shortfall_kg, fx.expected_shortfall_kg)
                self.assertEqual(plan.unused_budget_paise, fx.expected_unused_budget_paise)

                preview = compute_recovery_preview(fx.candidates, fx.goal)
                self.assertEqual(preview.physical_shortfall_kg, fx.expected_physical_shortfall_kg)
                self.assertEqual(preview.budget_shortfall_kg, fx.expected_budget_shortfall_kg)
                self.assertEqual(
                    preview.additional_budget_for_full_paise,
                    fx.expected_additional_budget_for_full_paise,
                )
                self.assertEqual(
                    preview.additional_budget_completes_goal,
                    fx.expected_additional_budget_completes_goal,
                )

        # Explicitly verify Fixture D never claims increasing budget alone completes 500 kg
        d_preview = compute_recovery_preview(
            fixtures["GOLDEN_D"].candidates, fixtures["GOLDEN_D"].goal
        )
        self.assertTrue(d_preview.supply_bottleneck)
        self.assertFalse(d_preview.additional_budget_completes_goal)
        self.assertIsNone(d_preview.additional_budget_for_full_paise)
        self.assertEqual(d_preview.uncapped_achievable_kg, 400)
        self.assertEqual(d_preview.additional_budget_for_max_available_paise, 1200 * 100)
        for opt in d_preview.options:
            if opt.option_kind == "INCREASE_BUDGET_CAP":
                self.assertFalse(opt.completes_original_goal)


class TestEligibilityAndScenarios(unittest.TestCase):
    def _rec(
        self,
        rid: str,
        sup: str = "S1",
        *,
        source_kind: SourceKind = SourceKind.PUBLISHED_LISTING,
        status: str = "PUBLISHED",
        commodity: str = "Tomato",
        variety: str | None = "Local",
        grade: str | None = "A",
        grade_verified: bool = True,
        locality: str | None = "Hyderabad",
        pickup_supported: bool | None = True,
        ready_on: date | None = date(2026, 12, 12),
        available_until: datetime | None = None,
        stock_kg: int = 100,
        rate_paise_per_kg: int = 2500,
        unit: str = "kg",
        pack_type: str = "DIVISIBLE_KG",
    ) -> CandidateRecord:
        return CandidateRecord(
            record_id=rid,
            supplier_id=sup,
            source_kind=source_kind,
            status=status,
            commodity=commodity,
            variety=variety,
            grade=grade,
            grade_verified=grade_verified,
            locality=locality,
            pickup_supported=pickup_supported,
            ready_on=ready_on,
            available_until=available_until,
            stock_kg=stock_kg,
            rate_paise_per_kg=rate_paise_per_kg,
            unit=unit,
            pack_type=pack_type,
        )

    def test_empty_zero_budget_unknown_and_uncapped_modes(self) -> None:
        lots = [ExecutableLot("L1", "S1", 10, 2500)]
        # Empty inventory
        empty = solve_exhaustive_reference([], 10, BudgetMode.CAPPED, 50_000)
        self.assertEqual(empty.status, "NO_SUPPLY")
        self.assertEqual(empty.allocated_kg, 0)
        self.assertEqual(empty.shortfall_kg, 10)

        # Zero budget
        zero_b = solve_exhaustive_reference(lots, 10, BudgetMode.CAPPED, 0)
        self.assertEqual(zero_b.allocated_kg, 0)
        self.assertEqual(zero_b.total_cost_paise, 0)
        self.assertEqual(zero_b.unused_budget_paise, 0)

        # Unknown budget must never behave as unlimited
        unk = solve_exhaustive_reference(lots, 10, BudgetMode.UNKNOWN, None)
        self.assertFalse(unk.executable)
        self.assertEqual(unk.status, "NEEDS_BUDGET_CONFIRMATION")
        self.assertEqual(unk.allocated_kg, 0)
        self.assertIsNone(unk.unused_budget_paise)

        # Explicit uncapped budget
        uncapped = solve_exhaustive_reference(lots, 10, BudgetMode.UNLIMITED, None)
        self.assertTrue(uncapped.executable)
        self.assertEqual(uncapped.allocated_kg, 10)
        self.assertEqual(uncapped.total_cost_paise, 25_000)
        self.assertIsNone(uncapped.unused_budget_paise)

        # Cap + 1 integer rounding boundary
        cap_exact = solve_exhaustive_reference([ExecutableLot("L1", "S1", 10, 2500)], 10, BudgetMode.CAPPED, 7499)
        self.assertEqual(cap_exact.allocated_kg, 2)
        cap_plus_one = solve_exhaustive_reference([ExecutableLot("L1", "S1", 10, 2500)], 10, BudgetMode.CAPPED, 7500)
        self.assertEqual(cap_plus_one.allocated_kg, 3)

    def test_equal_prices_stock_desc_vs_id_and_single_lot_tie_break(self) -> None:
        # Multi-lot: LOT_A has smaller ID but smaller stock (200) vs LOT_B (stock=300)
        lots = [
            ExecutableLot("LOT_A", "S1", 200, 2500),
            ExecutableLot("LOT_B", "S2", 300, 2500),
        ]
        res_multi = solve_exhaustive_reference(lots, 250, BudgetMode.UNLIMITED, split_mode=SplitMode.MULTI_LOT)
        self.assertEqual(res_multi.allocation_map(), {"LOT_B": 250})
        self.assertEqual(res_multi.lot_count, 1)

        # Multi-lot tie on lot_count=2 with 3 lots: LOT_C has stock 300, LOT_A and LOT_B have stock 200
        lots3 = [
            ExecutableLot("LOT_A", "S1", 200, 2500),
            ExecutableLot("LOT_B", "S2", 200, 2500),
            ExecutableLot("LOT_C", "S3", 300, 2500),
        ]
        res_multi3 = solve_exhaustive_reference(lots3, 400, BudgetMode.UNLIMITED, split_mode=SplitMode.MULTI_LOT)
        self.assertEqual(res_multi3.allocation_map(), {"LOT_C": 300, "LOT_A": 100})
        self.assertGreater(res_multi3.equally_optimal_count, 1)

        # Single-lot tie-break per C08: max qty, min cost, min count, stable ID asc
        res_single = solve_exhaustive_reference(lots, 150, BudgetMode.UNLIMITED, split_mode=SplitMode.SINGLE_LOT)
        self.assertEqual(res_single.allocation_map(), {"LOT_A": 150})
        self.assertEqual(res_single.equally_optimal_count, 2)

        # Undecided split mode computes single-lot baseline with confirmation flag
        res_undecided = solve_exhaustive_reference(lots, 400, BudgetMode.UNLIMITED, split_mode=SplitMode.UNDECIDED)
        self.assertEqual(res_undecided.allocation_map(), {"LOT_B": 300})
        self.assertTrue(res_undecided.requires_split_confirmation)

    def test_eligibility_three_buckets_isolation_and_bounds(self) -> None:
        now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
        candidates = [
            self._rec("OK_1", "SUP_1", stock_kg=50),
            self._rec("MKT_1", "SUP_1", source_kind=SourceKind.MARKET_OBSERVATION, stock_kg=90),
            self._rec("QTE_1", "SUP_1", source_kind=SourceKind.PRIVATE_QUOTE, stock_kg=90),
            self._rec("PACK_1", "SUP_1", pack_type="FIXED_PACK", unit="bag"),
            self._rec("EXPIRED_1", "SUP_1", available_until=datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)),
            self._rec("WRONG_CROP", "SUP_1", commodity="Onion"),
            self._rec("WRONG_GRADE", "SUP_1", grade="C"),
            self._rec("EXCL_SUP", "SUP_BAD"),
            self._rec("UNK_GRADE", "SUP_2", grade=None),
            self._rec("DECLARED_GRADE", "SUP_2", grade="A", grade_verified=False),
            self._rec("UNK_LOC", "SUP_2", locality=None),
            self._rec("LATE_READY", "SUP_2", ready_on=date(2026, 12, 15)),
        ]
        goal = GoalSpec(
            requested_kg=100,
            budget_mode=BudgetMode.UNLIMITED,
            commodity="Tomato",
            variety="Local",
            accepted_grades=("A",),
            allow_seller_declared_grade=False,
            allowed_localities=("Hyderabad",),
            needed_by=date(2026, 12, 13),
            require_pickup=True,
            supplier_scope=SupplierScope.EXCLUDE,
            excluded_supplier_ids=("SUP_BAD",),
        )
        rep = classify_candidates(candidates, goal, reference_time=now)
        self.assertEqual([c.record.record_id for c in rep.compatible], ["OK_1"])
        self.assertEqual(
            {c.record.record_id for c in rep.unknown},
            {"UNK_GRADE", "DECLARED_GRADE", "UNK_LOC"},
        )
        self.assertIn(UnknownReason.UNVERIFIED_SELLER_DECLARED_GRADE.value, rep.by_record_id("DECLARED_GRADE").reasons)  # type: ignore[union-attr]
        self.assertIn(ExclusionReason.NON_EXECUTABLE_SOURCE.value, rep.by_record_id("MKT_1").reasons)  # type: ignore[union-attr]
        self.assertIn(ExclusionReason.NON_EXECUTABLE_SOURCE.value, rep.by_record_id("QTE_1").reasons)  # type: ignore[union-attr]
        self.assertIn(ExclusionReason.UNSUPPORTED_FIXED_PACK.value, rep.by_record_id("PACK_1").reasons)  # type: ignore[union-attr]
        self.assertIn(ExclusionReason.SUPPLIER_EXCLUDED.value, rep.by_record_id("EXCL_SUP").reasons)  # type: ignore[union-attr]

        # Supplier allowlist (ONLY)
        goal_only = GoalSpec(
            requested_kg=100,
            budget_mode=BudgetMode.UNLIMITED,
            commodity="Tomato",
            supplier_scope=SupplierScope.ONLY,
            allowed_supplier_ids=("SUP_2",),
        )
        rep_only = classify_candidates([self._rec("A1", "SUP_1"), self._rec("A2", "SUP_2")], goal_only)
        self.assertEqual([c.record.record_id for c in rep_only.compatible], ["A2"])
        self.assertEqual(rep_only.by_record_id("A1").bucket, EligibilityBucket.EXCLUDED)  # type: ignore[union-attr]

        # Candidate bound exceeded must flag bounded_subset and globally_optimal_claimed=False
        many = [self._rec(f"L_{i}", f"S_{i}") for i in range(6)]
        bounded_plan = plan_procurement(many, GoalSpec(requested_kg=50, budget_mode=BudgetMode.UNLIMITED), max_candidates=5)
        self.assertTrue(bounded_plan.bounded_subset)
        self.assertFalse(bounded_plan.globally_optimal_claimed)

    def test_private_quote_isolation_and_non_mutating_recovery(self) -> None:
        quotes = [
            QuoteLot("Q1", "Vendor One", 40, 2000, confirmed=True),
            QuoteLot("Q2", "Vendor Two", 40, 1800, confirmed=False),
        ]
        q_plan = plan_quotes(quotes, 30, BudgetMode.CAPPED, 100_000)
        self.assertFalse(q_plan.executable)
        self.assertEqual(q_plan.allocation_map(), {"Q1": 30})
        self.assertEqual(q_plan.total_cost_paise, 60_000)

        # Non-mutating recovery preview leaves goal and candidates unmodified
        fixtures = get_golden_fixtures()
        fx_c = fixtures["GOLDEN_C"]
        goal_snapshot = copy.deepcopy(fx_c.goal)
        cand_snapshot = copy.deepcopy(fx_c.candidates)
        preview = compute_recovery_preview(fx_c.candidates, fx_c.goal)
        self.assertEqual(fx_c.goal, goal_snapshot)
        self.assertEqual(fx_c.candidates, cand_snapshot)
        self.assertTrue(any(opt.option_kind == "RESTORE_EXCLUDED_SUPPLIER" for opt in preview.options))

    def test_search_bound_exceeded_raises_explicitly(self) -> None:
        lots = [ExecutableLot(f"L{i}", "S1", 20, 1000 + i) for i in range(6)]
        with self.assertRaises(SearchBoundExceededError):
            solve_exhaustive_reference(lots, 50, BudgetMode.UNLIMITED, max_states=50)


class TestRandomizedAndMutationVerification(unittest.TestCase):
    def test_raw_cartesian_matches_exhaustive_oracle_on_tiny_cases(self) -> None:
        lots = (
            ExecutableLot("A", "S1", 3, 400),
            ExecutableLot("B", "S2", 4, 500),
            ExecutableLot("C", "S3", 3, 400),
        )
        for req in (0, 2, 5, 7, 12):
            for cap in (0, 900, 1800, 3500):
                for mode in (SplitMode.MULTI_LOT, SplitMode.SINGLE_LOT):
                    res = solve_exhaustive_reference(lots, req, BudgetMode.CAPPED, cap, split_mode=mode)
                    raw_obj = raw_cartesian_best_objective(lots, req, BudgetMode.CAPPED, cap, mode)
                    oracle_obj = (res.allocated_kg, -res.total_cost_paise, -res.lot_count)
                    self.assertEqual(oracle_obj, raw_obj)

    def test_1200_randomized_cases_zero_mismatches(self) -> None:
        summary = run_randomized_cross_check(seed=20261212, count=1200)
        self.assertEqual(summary["total_cases"], 1200)
        self.assertEqual(summary["mismatches"], 0)

    def test_mutation_detection_catches_buggy_allocators(self) -> None:
        # Mutant 1: forgets stock_kg descending tie-break
        lots_tie = (
            ExecutableLot("LOT_A", "S1", 200, 2500),
            ExecutableLot("LOT_B", "S2", 300, 2500),
        )
        self.assertEqual(
            verify_mutation_detection(
                mutated_wrong_tie_break, lots_tie, 250, BudgetMode.UNLIMITED, None, SplitMode.MULTI_LOT
            ),
            "OBJECTIVE_MISMATCH",
        )
        # Mutant 2: single-lot picks cheapest lot instead of max qty
        lots_single = (
            ExecutableLot("CHEAP_SMALL", "S1", 10, 2000),
            ExecutableLot("PRICIER_FULL", "S2", 50, 2500),
        )
        self.assertEqual(
            verify_mutation_detection(
                mutated_cheapest_single_lot,
                lots_single,
                50,
                BudgetMode.UNLIMITED,
                None,
                SplitMode.SINGLE_LOT,
            ),
            "OBJECTIVE_MISMATCH",
        )

    def test_comparator_batch_and_constraint_violation_checks(self) -> None:
        lots = [ExecutableLot("A", "S1", 10, 2500)]
        bad_budget = ProductionAllocationResult(
            case_id="BAD_BUDGET",
            executable=True,
            status="OPTIMAL",
            allocated_kg=10,
            total_cost_paise=25_000,
            allocations={"A": 10},
        )
        out = compare_allocation_result(
            lots, 10, BudgetMode.CAPPED, 20_000, SplitMode.MULTI_LOT, bad_budget
        )
        self.assertFalse(out.passed)
        self.assertEqual(out.verdict, "CONSTRAINT_VIOLATION")

        batch_payload = {
            "cases": [
                {
                    "lots": [{"lot_id": "A", "supplier_id": "S1", "stock_kg": 10, "rate_paise_per_kg": 2500}],
                    "requested_kg": 10,
                    "budget_mode": "CAPPED",
                    "budget_paise": 30_000,
                    "split_mode": "MULTI_LOT",
                    "candidate_result": {
                        "case_id": "BATCH_OK",
                        "executable": True,
                        "status": "OPTIMAL",
                        "allocated_kg": 10,
                        "total_cost_paise": 25_000,
                        "allocations": {"A": 10},
                    },
                }
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "batch.json"
            p.write_text(json.dumps(batch_payload), encoding="utf-8")
            report = compare_batch_payload(json.loads(p.read_text(encoding="utf-8")))
        self.assertEqual(report["total_cases"], 1)
        self.assertEqual(report["passed_cases"], 1)


class TestHardenedComparatorV2(unittest.TestCase):
    def test_or01_or02_executable_and_normalized_status_mismatches_caught(self) -> None:
        lots = [ExecutableLot("A", "S1", 10, 2500)]

        # OR-01: correct arithmetic, wrong executable=False on CAPPED plan
        wrong_exec = ProductionAllocationResult("OR01", False, "OPTIMAL", 10, 25_000, {"A": 10})
        out_exec = compare_allocation_result(
            lots, 10, BudgetMode.CAPPED, 30_000, SplitMode.MULTI_LOT, wrong_exec
        )
        self.assertFalse(out_exec.passed)
        self.assertEqual(out_exec.verdict, "EXECUTABLE_MISMATCH")

        # OR-02: correct arithmetic, wrong normalized business status
        wrong_status = ProductionAllocationResult(
            "OR02", True, "PARTIAL_OR_SHORTFALL", 10, 25_000, {"A": 10}
        )
        out_st = compare_allocation_result(
            lots, 10, BudgetMode.CAPPED, 30_000, SplitMode.MULTI_LOT, wrong_status
        )
        self.assertFalse(out_st.passed)
        self.assertEqual(out_st.verdict, "STATUS_MISMATCH")

        # Valid production alias (e.g. FULFILLED -> OPTIMAL) passes cleanly
        alias_ok = ProductionAllocationResult("OR02_ALIAS", True, "FULFILLED", 10, 25_000, {"A": 10})
        out_alias = compare_allocation_result(
            lots, 10, BudgetMode.CAPPED, 30_000, SplitMode.MULTI_LOT, alias_ok
        )
        self.assertTrue(out_alias.passed)
        self.assertEqual(normalize_plan_status("FULFILLED"), "OPTIMAL")

        # Authorization boundary: oracle/planner output cannot claim COMMITTED or authorizes_commit=True
        auth_viol = ProductionAllocationResult(
            "OR01_AUTH", True, "COMMITTED", 10, 25_000, {"A": 10}, authorizes_commit=True
        )
        out_auth = compare_allocation_result(
            lots, 10, BudgetMode.CAPPED, 30_000, SplitMode.MULTI_LOT, auth_viol
        )
        self.assertFalse(out_auth.passed)
        self.assertEqual(out_auth.verdict, "CONSTRAINT_VIOLATION")

    def test_or03_empty_batch_duplicates_and_missing_required_cases(self) -> None:
        with self.assertRaises(OracleValidationError):
            compare_batch_payload({"cases": []})

        single_case = {
            "lots": [{"lot_id": "A", "supplier_id": "S1", "stock_kg": 10, "rate_paise_per_kg": 2500}],
            "requested_kg": 10,
            "budget_mode": "CAPPED",
            "budget_paise": 30_000,
            "candidate_result": {
                "case_id": "DUP_ID",
                "executable": True,
                "status": "OPTIMAL",
                "allocated_kg": 10,
                "total_cost_paise": 25_000,
                "allocations": {"A": 10},
            },
        }
        with self.assertRaises(OracleValidationError):
            compare_batch_payload({"cases": [single_case, copy.deepcopy(single_case)]})

        rep = compare_batch_payload(
            {"cases": [single_case], "required_case_ids": ["DUP_ID", "GOLDEN_A"]}
        )
        self.assertFalse(rep["all_required_present"])
        self.assertEqual(rep["missing_required_case_ids"], ["GOLDEN_A"])

    def test_or04_or05_direct_dataclass_and_json_strict_validation(self) -> None:
        with self.assertRaises(OracleValidationError):
            ProductionAllocationResult("B1", True, "OPTIMAL", True, 0, {})  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            ProductionAllocationResult("B2", True, "OPTIMAL", 10, 10.5, {"A": 10})  # type: ignore[arg-type]
        with self.assertRaises(OracleValidationError):
            ProductionAllocationResult("B3", True, "OPTIMAL", 10, 25_000, {"A": -1})
        with self.assertRaises(OracleValidationError):
            ProductionAllocationResult.from_dict(
                {
                    "case_id": "B4",
                    "executable": True,
                    "status": "OPTIMAL",
                    "allocated_kg": 10,
                    "total_cost_paise": 25_000,
                    "allocations": {"A": True},
                }
            )

        lots = [ExecutableLot("A", "S1", 10, 2500, version=2)]
        unknown_lot = ProductionAllocationResult(
            "UNK_LOT", True, "OPTIMAL", 10, 25_000, {"UNKNOWN": 10}
        )
        out_unk = compare_allocation_result(
            lots, 10, BudgetMode.CAPPED, 30_000, SplitMode.MULTI_LOT, unknown_lot
        )
        self.assertEqual(out_unk.verdict, "CONSTRAINT_VIOLATION")

    def test_or06_extended_recovery_version_supplier_consent_and_bounds_checks(self) -> None:
        fixtures = get_golden_fixtures()
        fx_c = fixtures["GOLDEN_C"]
        elig = classify_candidates(list(fx_c.candidates), fx_c.goal)
        oracle_c = solve_exhaustive_reference(
            elig.executable_lots, fx_c.goal.requested_kg, fx_c.goal.budget_mode, fx_c.goal.budget_paise
        )
        prev_c = compute_recovery_preview(fx_c.candidates, fx_c.goal)

        # Wrong additional budget (+108 INR instead of +100 INR) -> METADATA_MISMATCH
        bad_extra = ProductionAllocationResult(
            "C_BAD_EXTRA",
            True,
            "PARTIAL_OR_SHORTFALL",
            496,
            1_279_200,
            {"LOT_A": 300, "LOT_C": 196},
            shortfall_kg=4,
            unused_budget_paise=800,
            physical_shortfall_kg=0,
            budget_shortfall_kg=4,
            additional_budget_for_full_paise=10_800,
            additional_budget_completes_goal=True,
        )
        out_extra = compare_allocation_result(
            elig.executable_lots,
            fx_c.goal.requested_kg,
            fx_c.goal.budget_mode,
            fx_c.goal.budget_paise,
            fx_c.goal.split_mode,
            bad_extra,
            oracle_result=oracle_c,
            recovery_preview=prev_c,
        )
        self.assertFalse(out_extra.passed)
        self.assertEqual(out_extra.verdict, "METADATA_MISMATCH")

        # Wrong selected_versions or selected_suppliers -> METADATA_MISMATCH
        bad_ver = ProductionAllocationResult(
            "C_BAD_VER",
            True,
            "PARTIAL_OR_SHORTFALL",
            496,
            1_279_200,
            {"LOT_A": 300, "LOT_C": 196},
            selected_versions={"LOT_A": 99, "LOT_C": 1},
            selected_suppliers={"LOT_A": "WRONG_SUP", "LOT_C": "SUP_C"},
            requires_partial_consent=False,  # False when partial consent IS required!
        )
        out_ver = compare_allocation_result(
            elig.executable_lots,
            fx_c.goal.requested_kg,
            fx_c.goal.budget_mode,
            fx_c.goal.budget_paise,
            fx_c.goal.split_mode,
            bad_ver,
            oracle_result=oracle_c,
            recovery_preview=prev_c,
        )
        self.assertFalse(out_ver.passed)
        self.assertEqual(out_ver.verdict, "METADATA_MISMATCH")

        # False global optimality claim on bounded subset -> CONSTRAINT_VIOLATION
        bounded_oracle = solve_exhaustive_reference(
            elig.executable_lots,
            fx_c.goal.requested_kg,
            fx_c.goal.budget_mode,
            fx_c.goal.budget_paise,
            bounded_subset=True,
        )
        false_global = ProductionAllocationResult(
            "C_FALSE_GLOBAL",
            True,
            "PARTIAL_OR_SHORTFALL",
            496,
            1_279_200,
            {"LOT_A": 300, "LOT_C": 196},
            bounded_subset=True,
            globally_optimal_claimed=True,
        )
        out_glob = compare_allocation_result(
            elig.executable_lots,
            fx_c.goal.requested_kg,
            fx_c.goal.budget_mode,
            fx_c.goal.budget_paise,
            fx_c.goal.split_mode,
            false_global,
            oracle_result=bounded_oracle,
        )
        self.assertFalse(out_glob.passed)
        self.assertEqual(out_glob.verdict, "CONSTRAINT_VIOLATION")


if __name__ == "__main__":
    unittest.main()
