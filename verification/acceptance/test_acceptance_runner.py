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
        self.assertEqual(rep["obligations_total"], 70)
        self.assertEqual(rep["application_and_manual_total"], rep["obligations_total"] - 1)
        self.assertTrue(bool(rep.get("docs_zip_sha256")))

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
        self.assertGreaterEqual(len(load_and_validate_scenarios()), 26)
        self.assertEqual(len(load_snapshot(Path("data/snapshots/mandi-2026-11-29.jsonl.gz")).rows), 5704)
        self.assertEqual(len(load_and_validate_viewports()["viewports"]), 5)
        self.assertEqual(len(load_and_validate_checklist()), 21)

    def test_t01_t02_separate_revisions_unit_scopes_and_dirty_conflict_controls(self) -> None:
        mat = load_and_validate_obligations()
        foritled = dict(mat)
        foritled["obligations"] = [dict(r, c1_execution_status="PASS") for r in mat["obligations"]]

        toolkit = {
            "tested_revision": "tk_sha_111",
            "workspace_dirty": False,
            "results": [
                {"module": m, "execution_status": "PASS", "tests_run": 6, "failures": 0, "errors": 0, "skipped": 0}
                for m in ("oracle", "voice", "challenges", "market", "reporting", "responsive")
            ],
        }
        # 1. Valid DIFFERENT toolkit revision vs C1 application revision succeeds!
        ext_diff_rev = {
            "s1": {
                "run_id": "run_xyz",
                "verification_revision": "tk_sha_111",
                "application_revision": "c1_app_sha_222",
                "application_service": "mandivoice",
                "workspace_dirty": False,
                "counts": {"total": 2, "passed": 2, "failed": 0, "blocked": 0, "not_run": 0},
                "cases": [
                    {
                        "case_id": "COMP-01",
                        "status": "PASS",
                        "assertions": ["race <= stock"],
                        "observed_assertions": [
                            {"assertion_id": "remaining_kg", "expected": 0, "observed": 0, "passed": True}
                        ],
                        "before_state": {"remaining_qty_kg": 300},
                        "after_state": {"remaining_qty_kg": 0},
                    },
                    {
                        "case_id": "C1_UNIT_MONEY_BOUNDS",
                        "status": "PASS",
                        "assertions": ["422 on bool"],
                        "observed_assertions": [
                            {"assertion_id": "bool_http_status", "expected": 422, "observed": 422, "passed": True}
                        ],
                    },
                ],
            }
        }
        rec = reconcile_obligations_from_evidence(
            foritled,
            verification_revision="tk_sha_111",
            application_revision="c1_app_sha_222",
            expected_run_id="run_xyz",
            toolkit_summary=toolkit,
            mutations_report={"passed": True},
            external_suites=ext_diff_rev,
        )
        self.assertEqual(rec["verification_revision"], "tk_sha_111")
        self.assertEqual(rec["application_revision"], "c1_app_sha_222")
        # Only COMP-01 & C1_UNIT_MONEY_BOUNDS executed on C1 -> app_and_manual_passed = 2; standalone domain unit PASS != C1 PASS!
        self.assertEqual(rec["application_and_manual_passed"], 2)
        # Meanwhile OBL_UNIT_REPORTING_AND_RUNNER (VERIFICATION_INFRASTRUCTURE_ONLY) passes cleanly from toolkit+mutations!
        infra_row = next(r for r in rec["obligations"] if r["obligation_id"] == "OBL_UNIT_REPORTING_AND_RUNNER")
        self.assertEqual(infra_row["derived_c1_status"], "PASS")
        oracle_row = next(r for r in rec["obligations"] if r["obligation_id"] == "OBL_UNIT_ORACLE_EXHAUSTIVE_AND_GOLDEN")
        self.assertEqual(oracle_row["derived_standalone_status"], "PASS")
        self.assertEqual(oracle_row["derived_c1_status"], "NOT_RUN")

        # 2. Stale toolkit evidence rejected
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_new",
                application_revision="c1_app_sha_222",
                toolkit_summary=toolkit,
                external_suites={},
            )

        # 3. Stale application evidence rejected
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_sha_111",
                application_revision="c1_app_newer",
                expected_run_id="run_xyz",
                toolkit_summary=toolkit,
                external_suites=ext_diff_rev,
            )

        # 4. Missing application revision rejected
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_sha_111",
                application_revision="c1_app_sha_222",
                expected_run_id="run_xyz",
                toolkit_summary=toolkit,
                external_suites={
                    "s1": {
                        "run_id": "run_xyz",
                        "application_service": "mandivoice",
                        "cases": [{"case_id": "COMP-01", "status": "PASS", "assertions": ["ok"]}],
                    }
                },
            )

        # 5. Conflicting run identity rejected
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_sha_111",
                application_revision="c1_app_sha_222",
                expected_run_id="expected_run_other",
                toolkit_summary=toolkit,
                external_suites=ext_diff_rev,
            )

        # 6. Evidence from unrelated application service rejected
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_sha_111",
                application_revision="c1_app_sha_222",
                expected_run_id="run_xyz",
                toolkit_summary=toolkit,
                external_suites={
                    "s1": {
                        "run_id": "run_xyz",
                        "application_revision": "c1_app_sha_222",
                        "application_service": "other_unrelated_app",
                        "cases": [{"case_id": "COMP-01", "status": "PASS", "assertions": ["ok"]}],
                    }
                },
            )

        # 7. Dirty workspace presented as clean / undisclosed live PASS rejected
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_sha_111",
                application_revision="c1_app_sha_222",
                expected_run_id="run_xyz",
                allow_dirty_workspace=False,
                toolkit_summary=toolkit,
                external_suites={
                    "s1": {
                        "run_id": "run_xyz",
                        "application_revision": "c1_app_sha_222",
                        "application_service": "mandivoice",
                        "workspace_dirty": True,
                        "claimed_clean": True,
                        "cases": [{"case_id": "COMP-01", "status": "PASS", "assertions": ["ok"]}],
                    }
                },
            )

        # 8. External PASS without structured observed_assertions (description-only or empty) rejected (T09)
        for bad_case in (
            {"case_id": "COMP-01", "status": "PASS", "assertions": []},
            {"case_id": "COMP-01", "status": "PASS", "assertions": ["generic success description"]},
            {
                "case_id": "UNKNOWN_FAKE_CASE",
                "status": "PASS",
                "observed_assertions": [{"assertion_id": "a", "expected": 1, "observed": 1, "passed": True}],
            },
            {
                "case_id": "COMP-01",
                "status": "PASS",
                "observed_assertions": [{"assertion_id": "stock", "expected": 0, "observed": 50, "passed": True}],
                "before_state": {"remaining": 300},
                "after_state": {"remaining": 50},
            },
            {
                "case_id": "COMP-01",
                "status": "PASS",
                "observed_assertions": [{"assertion_id": "stock", "expected": 0, "observed": 0, "passed": True}],
            },  # missing before_state / after_state
        ):
            with self.assertRaises(MatrixValidationError):
                reconcile_obligations_from_evidence(
                    mat,
                    verification_revision="tk_sha_111",
                    application_revision="c1_app_sha_222",
                    expected_run_id="run_xyz",
                    toolkit_summary=toolkit,
                    external_suites={
                        "s1": {
                            "run_id": "run_xyz",
                            "application_revision": "c1_app_sha_222",
                            "application_service": "mandivoice",
                            "cases": [bad_case],
                        }
                    },
                )

        # 9. Inconsistent suite counts rejected, and unexecuted EGM/AI Council/native speaker PASS rejected (T09)
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_sha_111",
                application_revision="c1_app_sha_222",
                expected_run_id="run_xyz",
                toolkit_summary=toolkit,
                external_suites={
                    "s1": {
                        "run_id": "run_xyz",
                        "application_revision": "c1_app_sha_222",
                        "application_service": "mandivoice",
                        "counts": {"total": 10, "passed": 10, "failed": 0, "blocked": 0, "not_run": 0},
                        "cases": ext_diff_rev["s1"]["cases"],
                    }
                },
            )
        with self.assertRaises(MatrixValidationError):
            reconcile_obligations_from_evidence(
                mat,
                verification_revision="tk_sha_111",
                application_revision="c1_app_sha_222",
                expected_run_id="run_xyz",
                toolkit_summary=toolkit,
                external_suites={},
                manual_evidence={
                    "OBL_MANUAL_INDEPENDENT_EGM_AND_COUNCIL": {
                        "application_revision": "c1_app_sha_222",
                        "status": "PASS",
                        "reviewer_id": "self_same_agent",
                        "procedure_ref": "skills/mandivoice-egm",
                        "review_outcome": "APPROVED",
                        "independent_fresh_context": False,  # self-review cannot pass independent EGM!
                    }
                },
            )


if __name__ == "__main__":
    unittest.main()
