"""Positive & negative contract tests for Farmer/Buyer Utility, Oracle Bridge, and Market Fallback (B4)."""

from __future__ import annotations

import unittest
from datetime import date

from verification.integration.commerce_market_suite import (
    CommerceContractViolation,
    assert_c1_allocator_bridge,
    assert_farmer_utility_and_publish_without_evidence,
    assert_market_application_contract,
    assert_quotes_clone_and_demand_contracts,
    assert_recovery_and_buyer_expenses,
    run_commerce_market_suite,
)
from verification.integration.config import TargetConfig
from verification.integration.evidence import EXIT_BLOCKED


class CommerceAndMarketContractTests(unittest.TestCase):
    def test_offline_suite_fails_closed_when_c1_absent(self) -> None:
        summary, ec = run_commerce_market_suite(TargetConfig())
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["overall_status"], "NOT_RUN")
        self.assertEqual(summary["counts"]["not_run"], 5)

    def test_comm01_farmer_proceeds_negative_and_unknown_expenses(self) -> None:
        # Negative net proceeds allowed when selling expense > gross; never called profit
        assert_farmer_utility_and_publish_without_evidence(
            qty_kg=100,
            ask_rate_paise_per_kg=1000,
            entered_expenses_paise=150_000,
            comparison_response={"gross_paise": 100_000, "net_proceeds_paise": -50_000, "expenses_known": True},
            draft_version_before_reject=2,
            draft_version_after_reject=2,
            publish_status_when_market_unavailable=201,
        )
        # Unknown expenses distinct from zero
        assert_farmer_utility_and_publish_without_evidence(
            qty_kg=100,
            ask_rate_paise_per_kg=1000,
            entered_expenses_paise=None,
            comparison_response={"gross_paise": 100_000, "net_proceeds_paise": None, "expenses_known": False},
            draft_version_before_reject=2,
            draft_version_after_reject=2,
            publish_status_when_market_unavailable=201,
        )
        with self.assertRaises(CommerceContractViolation):
            assert_farmer_utility_and_publish_without_evidence(
                qty_kg=100,
                ask_rate_paise_per_kg=1000,
                entered_expenses_paise=None,
                comparison_response={"gross_paise": 100_000, "net_proceeds_paise": 100_000, "expenses_known": True},
                draft_version_before_reject=2,
                draft_version_after_reject=2,
                publish_status_when_market_unavailable=201,
            )

    def test_comm02_c1_allocator_bridge_connects_to_module1_oracle(self) -> None:
        good_batch = {
            "required_case_ids": ["GOLDEN_A"],
            "cases": [
                {
                    "lots": [
                        {"lot_id": "A", "supplier_id": "SA", "stock_kg": 300, "rate_paise_per_kg": 2500, "version": 1},
                        {"lot_id": "B", "supplier_id": "SB", "stock_kg": 200, "rate_paise_per_kg": 2600, "version": 1},
                        {"lot_id": "C", "supplier_id": "SC", "stock_kg": 200, "rate_paise_per_kg": 2700, "version": 1},
                    ],
                    "requested_kg": 500,
                    "budget_mode": "CAPPED",
                    "budget_paise": 1_300_000,
                    "split_mode": "MULTI_LOT",
                    "candidate_result": {
                        "case_id": "GOLDEN_A",
                        "executable": True,
                        "status": "OPTIMAL",
                        "allocated_kg": 500,
                        "total_cost_paise": 1_270_000,
                        "allocations": {"A": 300, "B": 200},
                        "unused_budget_paise": 30_000,
                    },
                }
            ],
        }
        rep = assert_c1_allocator_bridge(good_batch)
        self.assertEqual(rep["passed_cases"], 1)

        bad_batch = dict(good_batch)
        bad_batch["cases"] = [dict(good_batch["cases"][0])]
        bad_batch["cases"][0]["candidate_result"] = dict(good_batch["cases"][0]["candidate_result"], executable=False)
        with self.assertRaises(CommerceContractViolation):
            assert_c1_allocator_bridge(bad_batch)

    def test_comm03_04_05_recovery_quotes_clone_demand_and_market(self) -> None:
        assert_recovery_and_buyer_expenses(
            goal_revision_before_preview=3,
            goal_revision_after_preview=3,
            preview_payload={"extra_budget_for_full_paise": 10_000, "read_only": True},
            buyer_expense_comparison={"goods_cost_paise": 1_270_000, "total_with_additional_paise": None},
            goods_cost_paise=1_270_000,
            additional_costs_paise=None,
        )
        with self.assertRaises(CommerceContractViolation):
            assert_recovery_and_buyer_expenses(
                goal_revision_before_preview=3,
                goal_revision_after_preview=4,
                preview_payload={"read_only": True},
                buyer_expense_comparison={"goods_cost_paise": 1_270_000, "total_with_additional_paise": 1_270_000},
                goods_cost_paise=1_270_000,
                additional_costs_paise=None,
            )

        assert_quotes_clone_and_demand_contracts(
            quote_plan_response={"selected_quote_ids": ["Q1"], "executable": False, "listing_ids": []},
            confirmed_quote_ids=["Q1"],
            unconfirmed_quote_ids=["Q2"],
            cloned_goal_payload={"id": "G2", "cloned_from_id": "G1", "reused_consent_ids": []},
            original_goal_id="G1",
            public_demand_payload={"id": "D1", "qty_kg": 500, "status": "PUBLISHED"},
            private_canary="13999111",
            farmer_opportunities_payload=[{"id": "D1", "status": "PUBLISHED"}],
        )
        with self.assertRaises(CommerceContractViolation):
            assert_quotes_clone_and_demand_contracts(
                quote_plan_response={"selected_quote_ids": ["Q2"], "executable": False},
                confirmed_quote_ids=["Q1"],
                unconfirmed_quote_ids=["Q2"],
                cloned_goal_payload={"id": "G2", "cloned_from_id": "G1"},
                original_goal_id="G1",
                public_demand_payload={"id": "D1"},
                private_canary="13999111",
                farmer_opportunities_payload=[],
            )

        # Market < 3 historical observations -> must be UNAVAILABLE
        sparse_rows = [
            {
                "commodity": "Tomato",
                "variety": "Local",
                "grade": "A",
                "market": "Madanapalle",
                "district": "Chittoor",
                "state": "AP",
                "date": "2026-11-25",
                "min_price": 2400,
                "modal_price": 2500,
                "max_price": 2600,
                "unit": "INR_PER_QUINTAL",
                "source": "AGMARKNET",
            }
        ]
        assert_market_application_contract(
            market_ref_payload={"kind": "UNAVAILABLE"},
            rows_for_reference_check=sparse_rows,
            commodity="Tomato",
            reference_date=date(2026, 12, 12),
        )
        with self.assertRaises(CommerceContractViolation):
            assert_market_application_contract(
                market_ref_payload={"kind": "HISTORICAL", "source": "AGMARKNET", "geographic_scope": "DISTRICT", "unit": "INR_PER_QUINTAL", "sample_count": 2},
            )


if __name__ == "__main__":
    unittest.main()
