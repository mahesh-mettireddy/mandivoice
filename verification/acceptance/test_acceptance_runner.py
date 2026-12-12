"""Negative & positive controls for full C1 acceptance runner and fixture preservation (B8-B9)."""

from __future__ import annotations

import unittest
from pathlib import Path

from verification.acceptance.matrix import (
    MatrixValidationError,
    load_and_validate_obligations,
    reconcile_obligations_from_evidence,
)
from verification.acceptance.runner import run_full_acceptance
from verification.challenges.schema import load_and_validate_scenarios
from verification.integration.config import TargetConfig
from verification.integration.evidence import EXIT_BLOCKED
from verification.market.reader import load_snapshot
from verification.oracle.fixtures import get_golden_fixtures
from verification.oracle.randomized import generate_randomized_cases
from verification.reporting.ingest import EvidenceValidationError, parse_challenge_report_json, parse_junit_xml
from verification.responsive.validator import load_and_validate_checklist, load_and_validate_viewports
from verification.voice.schema import load_and_validate_corpus


class AcceptanceRunnerAndControlsTests(unittest.TestCase):
    def test_full_acceptance_returns_nonzero_not_run_when_c1_unavailable(self) -> None:
        rep = run_full_acceptance(TargetConfig())
        self.assertEqual(rep["standalone_toolkit_status"], "PASS")
        self.assertEqual(rep["c1_acceptance_passed_count"], 0)
        self.assertEqual(rep["c1_acceptance_pass_rate_pct"], 0.0)
        self.assertEqual(rep["full_c1_acceptance_status"], "NOT_RUN")
        self.assertEqual(rep["exit_code"], EXIT_BLOCKED)
        self.assertEqual(rep["obligations_asset_coverage_count"], rep["obligations_total"])

    def test_negative_controls_empty_skipped_forged_evidence_never_pass(self) -> None:
        all_skipped = parse_junit_xml(
            '<testsuite name="pg16" tests="2" failures="0" errors="0" skipped="2"><testcase name="a"><skipped/></testcase><testcase name="b"><skipped/></testcase></testsuite>'
        )
        self.assertEqual(all_skipped["status"], "NOT_RUN")
        with self.assertRaises(EvidenceValidationError):
            parse_challenge_report_json({"results": []})

    def test_required_baseline_fixtures_remain_intact(self) -> None:
        self.assertEqual(len(get_golden_fixtures()), 4)
        self.assertEqual(len(generate_randomized_cases()), 1200)
        self.assertEqual(len(load_and_validate_corpus()), 42)
        self.assertEqual(len(load_and_validate_scenarios()), 26)
        self.assertEqual(len(load_snapshot(Path("data/snapshots/mandi-2026-11-29.jsonl.gz")).rows), 5704)
        self.assertEqual(len(load_and_validate_viewports()["viewports"]), 5)
        self.assertEqual(len(load_and_validate_checklist()), 21)

    def test_reconcile_ignores_static_json_status_and_enforces_revision_and_assertions(self) -> None:
        mat = load_and_validate_obligations()
        # Inject fake static PASS in memory copy — reconciliation MUST ignore it!
        foritled = dict(mat)
        foritled["obligations"] = [dict(r, c1_execution_status="PASS") for r in mat["obligations"]]

        toolkit = {
            "tested_revision": "rev999",
            "results": [
                {"module": "oracle", "execution_status": "PASS", "tests_run": 19, "failures": 0, "errors": 0, "skipped": 0}
            ],
        }
        ext_not_run = {
            "s1": {
                "tested_revision": "rev999",
                "cases": [{"case_id": "COMP-01", "status": "NOT_RUN", "assertions": []}],
            }
        }
        rec = reconcile_obligations_from_evidence(
            foritled,
            target_revision="rev999",
            toolkit_summary=toolkit,
            external_suites=ext_not_run,
        )
        self.assertTrue(rec["derived_from_execution_evidence"])
        self.assertEqual(rec["c1_execution_counts"]["PASS"], 0)
        self.assertEqual(rec["c1_acceptance_pass_pct"], 0.0)

        # Revision mismatch fails closed
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                target_revision="rev999",
                toolkit_summary=toolkit,
                external_suites={"s1": {"tested_revision": "stale_rev", "cases": []}},
            )

        # External PASS without observed assertions fails closed
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                target_revision="rev999",
                toolkit_summary=toolkit,
                external_suites={"s1": {"tested_revision": "rev999", "cases": [{"case_id": "COMP-01", "status": "PASS", "assertions": []}]}},
            )

        # Valid revision-bound external PASS updates only that verified obligation cleanly
        rec_ok = reconcile_obligations_from_evidence(
            mat,
            target_revision="rev999",
            toolkit_summary=toolkit,
            external_suites={"s1": {"tested_revision": "rev999", "cases": [{"case_id": "COMP-01", "status": "PASS", "assertions": ["observed stock race <= remaining"]}]}},
        )
        self.assertEqual(rec_ok["c1_execution_counts"]["PASS"], 1)


if __name__ == "__main__":
    unittest.main()
