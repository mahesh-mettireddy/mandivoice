"""Unit tests for the fail-closed runner (RUN-01..04), mutation suite, and cross-module acceptance."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from verification.mutation_suite import MUTANTS, run_mutation_suite
from verification.reporting.aggregator import build_acceptance_report
from verification.reporting.ingest import (
    EvidenceValidationError,
    parse_challenge_report_json,
    parse_junit_xml,
    parse_market_report_json,
    parse_toolkit_summary_json,
)
from verification.reporting.render import render_html_report, render_markdown_summary
from verification.run_all import run_suite


class RunnerAndMutationsTests(unittest.TestCase):
    def test_run_01_missing_module_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mod_ok = root / "verification" / "okmod"
            mod_missing = root / "verification" / "missmod"
            mod_ok.mkdir(parents=True)
            mod_missing.mkdir(parents=True)
            (mod_ok / "test_ok.py").write_text(
                "import unittest\n\nclass Ok(unittest.TestCase):\n    def test_pass(self):\n        self.assertEqual(1, 1)\n",
                encoding="utf-8",
            )
            modules_map = {
                "oracle": {"name": "OK", "dir": "verification/okmod", "gate": "G05"},
                "voice": {"name": "Missing", "dir": "verification/missmod", "gate": "G02"},
            }
            status_file = root / "MODULE_STATUS.json"
            status_file.write_text(
                json.dumps(
                    {
                        "modules": {
                            "oracle": {"implementation_status": "VERIFIED"},
                            "voice": {"implementation_status": "PLANNED"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            summary = run_suite(
                repo_root=root,
                status_file=status_file,
                modules_map=modules_map,
                quiet=True,
            )
            self.assertEqual(summary["execution_scope"], "FULL_SUITE")
            self.assertEqual(summary["exit_code"], 1)
            self.assertFalse(summary["complete_toolkit_accepted"])
            self.assertEqual(summary["results"][0]["execution_status"], "PASS")
            self.assertEqual(summary["results"][1]["execution_status"], "NOT_IMPLEMENTED")

    def test_run_02_zero_tests_and_skipped_tests_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mod_zero = root / "verification" / "zeromod"
            mod_skip = root / "verification" / "skipmod"
            mod_zero.mkdir(parents=True)
            mod_skip.mkdir(parents=True)
            (mod_zero / "test_empty.py").write_text("# empty test file\n", encoding="utf-8")
            (mod_skip / "test_skip.py").write_text(
                "import unittest\n\nclass Sk(unittest.TestCase):\n    @unittest.skip('later')\n    def test_s(self):\n        self.fail('not run')\n",
                encoding="utf-8",
            )
            modules_map = {
                "oracle": {"name": "Zero", "dir": "verification/zeromod", "gate": "G05"},
                "voice": {"name": "Skip", "dir": "verification/skipmod", "gate": "G02"},
            }
            status_file = root / "MODULE_STATUS.json"
            status_file.write_text(json.dumps({"modules": {}}), encoding="utf-8")
            summary = run_suite(
                repo_root=root,
                status_file=status_file,
                modules_map=modules_map,
                quiet=True,
            )
            self.assertEqual(summary["exit_code"], 1)
            self.assertFalse(summary["complete_toolkit_accepted"])
            r0, r1 = summary["results"]
            self.assertEqual(r0["execution_status"], "FAIL")
            self.assertEqual(r0["tests_run"], 0)
            self.assertNotEqual(r0["exit_code"], 0)
            self.assertEqual(r1["execution_status"], "FAIL")
            self.assertEqual(r1["skipped"], 1)
            self.assertNotEqual(r1["exit_code"], 0)

    def test_run_03_subprocess_timeout_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mod_slow = root / "verification" / "slowmod"
            mod_slow.mkdir(parents=True)
            (mod_slow / "test_slow.py").write_text(
                "import time, unittest\n\nclass Slow(unittest.TestCase):\n    def test_sleep(self):\n        time.sleep(2.0)\n",
                encoding="utf-8",
            )
            modules_map = {
                "oracle": {"name": "Slow", "dir": "verification/slowmod", "gate": "G05"},
            }
            status_file = root / "MODULE_STATUS.json"
            status_file.write_text(json.dumps({"modules": {}}), encoding="utf-8")
            summary = run_suite(
                timeout_s=0.3,
                repo_root=root,
                status_file=status_file,
                modules_map=modules_map,
                quiet=True,
            )
            self.assertEqual(summary["exit_code"], 1)
            self.assertFalse(summary["complete_toolkit_accepted"])
            r0 = summary["results"][0]
            self.assertEqual(r0["execution_status"], "TIMEOUT")
            self.assertEqual(r0["exit_code"], 124)
            self.assertTrue(r0["timed_out"])
            self.assertIn("timeout", r0["timeout_diagnostic"].lower())

    def test_run_04_stale_status_and_partial_scope_distinction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mod_bad = root / "verification" / "badmod"
            mod_ok = root / "verification" / "okmod"
            mod_bad.mkdir(parents=True)
            mod_ok.mkdir(parents=True)
            (mod_ok / "test_ok.py").write_text(
                "import unittest\n\nclass Ok(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            modules_map = {
                "oracle": {"name": "BadClaim", "dir": "verification/badmod", "gate": "G05"},
                "voice": {"name": "OK", "dir": "verification/okmod", "gate": "G02"},
            }
            status_file = root / "MODULE_STATUS.json"
            status_file.write_text(
                json.dumps(
                    {
                        "modules": {
                            "oracle": {"implementation_status": "VERIFIED"},
                            "voice": {"implementation_status": "VERIFIED"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            full = run_suite(
                repo_root=root,
                status_file=status_file,
                modules_map=modules_map,
                quiet=True,
            )
            self.assertTrue(full["stale_status_detected"])
            self.assertEqual(full["stale_status_modules"], ["oracle"])
            self.assertFalse(full["complete_toolkit_accepted"])

            partial = run_suite(
                module="voice",
                repo_root=root,
                status_file=status_file,
                modules_map=modules_map,
                quiet=True,
            )
            self.assertEqual(partial["execution_scope"], "PARTIAL_MODULE")
            self.assertEqual(partial["exit_code"], 0)
            self.assertFalse(partial["complete_toolkit_accepted"])

    def test_targeted_adversarial_mutations_all_detected(self) -> None:
        report = run_mutation_suite()
        self.assertEqual(report["targeted_mutants"], len(MUTANTS))
        self.assertGreaterEqual(report["targeted_mutants"], 14)
        self.assertEqual(
            report["surviving_mutants"],
            0,
            msg=f"Surviving mutants detected: {report['surviving_ids']}",
        )
        self.assertTrue(report["passed"])

    def test_cross_module_acceptance_matrix_and_distinctions(self) -> None:
        # 1. Partial toolkit summary cannot yield COMPLETE toolkit pass
        partial_summary = parse_toolkit_summary_json(
            {
                "tested_revision": "rev123",
                "results": [
                    {"module": "oracle", "execution_status": "PASS", "exit_code": 0, "tests_run": 19},
                ],
            }
        )
        report_partial = build_acceptance_report(
            revision="rev123",
            branch="test/verification-toolkit",
            environment={"python": "3.11", "platform": "win32"},
            commands=[{"command": "python verification/run_all.py --module oracle", "exit_code": 0}],
            module_statuses={"oracle": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G05"]}},
            toolkit_summary=partial_summary,
        )
        self.assertEqual(report_partial["declared_scope_toolkit_status"], "PASS")
        self.assertEqual(report_partial["complete_toolkit_acceptance"], "INCOMPLETE")
        self.assertEqual(report_partial["overall_c1_application_acceptance"], "NOT_RUN")

        # 2. All 6 modules passing STILL keeps C1 application acceptance NOT_RUN without external PG/C1 evidence
        full_summary = parse_toolkit_summary_json(
            {
                "tested_revision": "rev123",
                "results": [
                    {"module": m, "execution_status": "PASS", "exit_code": 0, "tests_run": 5}
                    for m in ("oracle", "voice", "challenges", "market", "reporting", "responsive")
                ],
            }
        )
        mod_meta = {
            "oracle": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G05"]},
            "voice": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G02"]},
            "challenges": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G01", "G06"]},
            "market": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G03"]},
            "reporting": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G11"]},
            "responsive": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G10"]},
        }
        report_full = build_acceptance_report(
            revision="rev123",
            branch="test/verification-toolkit",
            environment={"python": "3.11", "platform": "win32"},
            commands=[{"command": "python verification/run_all.py", "exit_code": 0}],
            module_statuses=mod_meta,
            toolkit_summary=full_summary,
        )
        self.assertEqual(report_full["complete_toolkit_acceptance"], "PASS")
        self.assertEqual(report_full["overall_c1_application_acceptance"], "NOT_RUN")
        self.assertEqual(report_full["evidence_domains"]["production_allocator_comparison"]["status"], "NOT_RUN")
        self.assertEqual(report_full["evidence_domains"]["integrated_postgresql_tests"]["status"], "NOT_RUN")
        self.assertEqual(report_full["evidence_domains"]["provider_feasibility_testing"]["status"], "NOT_RUN")
        self.assertEqual(report_full["evidence_domains"]["real_browser_verification"]["status"], "NOT_RUN")

        html = render_html_report(report_full)
        md = render_markdown_summary(report_full)
        self.assertIn("NOT_RUN", html)
        self.assertIn("NOT_RUN", md)

        # 3. Malformed external evidence inputs fail closed cleanly
        with self.assertRaises(EvidenceValidationError):
            parse_junit_xml("<testsuite><unclosed>")
        with self.assertRaises(EvidenceValidationError):
            parse_challenge_report_json({"results": []})
        with self.assertRaises(EvidenceValidationError):
            parse_market_report_json({"invalid": True})


if __name__ == "__main__":
    unittest.main()
