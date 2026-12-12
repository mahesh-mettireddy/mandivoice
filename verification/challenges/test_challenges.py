"""Automated tests for Module 3 parameterized mentor challenge suite."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from verification.challenges import (
    ALL_GATES,
    ChallengeValidationError,
    evaluate_challenge_results,
    gate_coverage_report,
    instantiate_challenge,
    load_and_validate_scenarios,
    render_challenge_cards,
    select_scenarios,
    validate_mentor_parameters,
    validate_scenarios_data,
)


class TestChallengeSuiteValidation(unittest.TestCase):
    def test_loads_26_scenarios_with_full_g01_to_g11_coverage(self) -> None:
        scenarios = load_and_validate_scenarios()
        self.assertGreaterEqual(len(scenarios), 26)
        cov = gate_coverage_report(scenarios)
        self.assertEqual(cov["gates_covered"], 11)
        self.assertEqual(cov["gates_missing"], [])
        self.assertEqual(cov["execution_status"], "NOT_RUN")
        for s in scenarios:
            self.assertEqual(s.execution_status, "NOT_RUN")

    def test_schema_rejects_duplicates_missing_gates_and_bad_voice_refs(self) -> None:
        raw = json.loads(
            (Path(__file__).resolve().parent / "scenarios.json").read_text(encoding="utf-8")
        )
        # Duplicate scenario_id
        with self.assertRaises(ChallengeValidationError):
            validate_scenarios_data([raw[0], copy.deepcopy(raw[0])], require_full_gate_coverage=False)

        # Missing gate coverage when required
        with self.assertRaises(ChallengeValidationError):
            validate_scenarios_data([raw[0]], require_full_gate_coverage=True)

        # Unknown voice fixture ref
        bad_ref = copy.deepcopy(raw[0])
        bad_ref["voice_fixture_refs"] = ["VOICE_NONEXISTENT_999"]
        with self.assertRaises(ChallengeValidationError):
            validate_scenarios_data([bad_ref], require_full_gate_coverage=False)

    def test_mentor_parameter_validation_rejects_invalid_types_and_bounds(self) -> None:
        scenarios = {s.scenario_id: s for s in load_and_validate_scenarios()}
        chal3 = scenarios["CHAL_03_BUYER_GOAL_CREATE"]
        with self.assertRaises(ChallengeValidationError):
            validate_mentor_parameters(chal3, {"requested_kg": True})
        with self.assertRaises(ChallengeValidationError):
            validate_mentor_parameters(chal3, {"budget_paise": 1200.5})
        with self.assertRaises(ChallengeValidationError):
            validate_mentor_parameters(chal3, {"requested_kg": -10})
        with self.assertRaises(ChallengeValidationError):
            validate_mentor_parameters(chal3, {"unknown_param": 1})


class TestDynamicOracleInstantiationAndResults(unittest.TestCase):
    def setUp(self) -> None:
        self.scenarios = load_and_validate_scenarios()
        self.by_id = {s.scenario_id: s for s in self.scenarios}

    def test_dynamic_oracle_recomputation_for_arbitrary_mentor_inputs(self) -> None:
        # Default CHAL_05 -> Fixture C (496 kg, 12792 INR, +100 INR)
        inst_def = instantiate_challenge(self.by_id["CHAL_05_CHANGE_BUYER_BUDGET"])
        self.assertEqual(inst_def["expected_oracle"]["allocated_kg"], 496)
        self.assertEqual(inst_def["expected_oracle"]["total_cost_paise"], 12_792 * 100)
        self.assertEqual(inst_def["expected_oracle"]["additional_budget_for_full_paise"], 100 * 100)

        # Mentor changes budget to 10000 INR -> 374 kg: A:300 (7500) + C:92 (2484) = 392 kg, 9984 INR!
        inst_custom = instantiate_challenge(
            self.by_id["CHAL_05_CHANGE_BUYER_BUDGET"],
            {"revised_budget_paise": 10_000 * 100},
        )
        self.assertEqual(inst_custom["expected_oracle"]["allocated_kg"], 392)
        self.assertEqual(inst_custom["expected_oracle"]["total_cost_paise"], 9_984 * 100)
        self.assertEqual(inst_custom["expected_oracle"]["shortfall_kg"], 108)
        self.assertEqual(inst_custom["expected_oracle"]["unused_budget_paise"], 16 * 100)
        self.assertEqual(
            inst_custom["expected_oracle"]["additional_budget_for_full_paise"], 2_900 * 100
        )

        # CHAL_10 toggle newly available lot False vs True
        inst_before = instantiate_challenge(
            self.by_id["CHAL_10_NEW_ELIGIBLE_SUPPLY"], {"new_lot_enabled": False}
        )
        self.assertEqual(inst_before["expected_oracle"]["allocated_kg"], 250)
        self.assertEqual(inst_before["expected_oracle"]["shortfall_kg"], 150)

        inst_after = instantiate_challenge(
            self.by_id["CHAL_10_NEW_ELIGIBLE_SUPPLY"], {"new_lot_enabled": True}
        )
        self.assertEqual(inst_after["expected_oracle"]["allocated_kg"], 400)
        self.assertEqual(inst_after["expected_oracle"]["allocations"], {"LOT_NEW": 200, "LOT_A": 200})

    def test_selection_and_card_rendering(self) -> None:
        g08 = select_scenarios(self.scenarios, gate="G08")
        self.assertGreaterEqual(len(g08), 5)
        adv = select_scenarios(self.scenarios, role="ADVERSARIAL")
        self.assertEqual({s.scenario_id for s in adv}, {"CHAL_14_PRIVATE_BUDGET_CANARY", "CHAL_15_FORGED_OWNER_OR_ROLE"})
        cards_md = render_challenge_cards(g08)
        self.assertIn("CHAL_23_BILATERAL_AGREEMENT", cards_md)
        self.assertIn("NOT_RUN", cards_md)

    def test_result_import_validation_positive_and_negative(self) -> None:
        # Valid supplied result matching recomputed oracle
        valid_payload = {
            "results": [
                {
                    "scenario_id": "CHAL_03_BUYER_GOAL_CREATE",
                    "status": "PASS",
                    "parameters": {"requested_kg": 450, "budget_paise": 1_200_000},
                    "observed_procurement": {
                        "allocated_kg": 450,
                        "total_cost_paise": 1_140_000,
                        "shortfall_kg": 0,
                        "allocations": {"LOT_A": 300, "LOT_B": 150},
                    },
                    "forbidden_outcomes_observed": [],
                    "evidence": {"request_id": "test-req-1"},
                }
            ]
        }
        rep_ok = evaluate_challenge_results(self.scenarios, valid_payload)
        self.assertEqual(rep_ok["passed_count"], 1)
        self.assertEqual(rep_ok["failed_count"], 0)

        # Negative: PASS without evidence rejected
        with self.assertRaises(ChallengeValidationError):
            evaluate_challenge_results(
                self.scenarios,
                {"results": [{"scenario_id": "CHAL_01_SELLER_REGISTER", "status": "PASS"}]},
            )

        # Negative: wrong oracle arithmetic downgraded to FAIL
        bad_math_payload = copy.deepcopy(valid_payload)
        bad_math_payload["results"][0]["observed_procurement"]["total_cost_paise"] = 999_999
        rep_bad = evaluate_challenge_results(self.scenarios, bad_math_payload)
        self.assertEqual(rep_bad["failed_count"], 1)
        self.assertEqual(rep_bad["results"][0]["validated_status"], "FAIL")

        # Negative: forbidden outcome observed downgrades PASS to FAIL
        bad_forb = {
            "results": [
                {
                    "scenario_id": "CHAL_14_PRIVATE_BUDGET_CANARY",
                    "status": "PASS",
                    "forbidden_outcomes_observed": ["CANARY_FOUND_IN_SELLER_ERROR"],
                    "evidence": {"log": "checked"},
                }
            ]
        }
        rep_forb = evaluate_challenge_results(self.scenarios, bad_forb)
        self.assertEqual(rep_forb["failed_count"], 1)


if __name__ == "__main__":
    unittest.main()
