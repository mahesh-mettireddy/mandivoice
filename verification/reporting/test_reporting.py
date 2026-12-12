"""Automated tests for Module 5 acceptance evidence reporting (B16/C15/G01-G11)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from verification.reporting import (
    EvidenceValidationError,
    build_acceptance_report,
    compute_nearest_rank_percentile,
    parse_challenge_report_json,
    parse_junit_xml,
    parse_market_report_json,
    parse_oracle_comparison_json,
    parse_responsive_report_json,
    parse_toolkit_summary_json,
    parse_voice_eval_json,
    redact_sensitive_text,
    render_html_report,
    render_json_report,
    render_markdown_summary,
)


class TestIngestionAndValidation(unittest.TestCase):
    def test_junit_xml_parsing_pass_and_fail(self) -> None:
        ok_xml = """<?xml version="1.0" encoding="utf-8"?>
        <testsuites>
          <testsuite name="pg16" tests="2" failures="0" errors="0" skipped="0">
            <testcase classname="test_pg" name="test_race_1"/>
            <testcase classname="test_pg" name="test_race_2"/>
          </testsuite>
        </testsuites>"""
        parsed_ok = parse_junit_xml(ok_xml)
        self.assertEqual(parsed_ok["status"], "PASS")
        self.assertEqual(parsed_ok["total"], 2)
        self.assertEqual(parsed_ok["passed"], 2)

        fail_xml = """<testsuite name="pg16" tests="2" failures="1" errors="0" skipped="0">
          <testcase classname="test_pg" name="test_oversell">
            <failure message="stock became negative">AssertionError</failure>
          </testcase>
          <testcase classname="test_pg" name="test_ok"/>
        </testsuite>"""
        parsed_fail = parse_junit_xml(fail_xml)
        self.assertEqual(parsed_fail["status"], "FAIL")
        self.assertEqual(len(parsed_fail["failed_assertions"]), 1)
        self.assertEqual(parsed_fail["failed_assertions"][0]["name"], "test_oversell")

    def test_malformed_inputs_rejected(self) -> None:
        with self.assertRaises(EvidenceValidationError):
            parse_junit_xml("<not-closed>")
        with self.assertRaises(EvidenceValidationError):
            parse_junit_xml("<wrongroot/>")
        with self.assertRaises(EvidenceValidationError):
            parse_toolkit_summary_json({"bad": 1})
        with self.assertRaises(EvidenceValidationError):
            parse_oracle_comparison_json({"total_cases": True, "passed_cases": 0, "failed_cases": 0, "outcomes": []})
        with self.assertRaises(EvidenceValidationError):
            parse_voice_eval_json(
                {
                    "corpus_size": 42,
                    "evaluated_count": 42,
                    "first_pass": {},
                    "post_clarification": {},
                    "unsafe_mutation_cases": 0,
                    "native_speaker_verified": True,
                }
            )
        with self.assertRaises(EvidenceValidationError):
            parse_challenge_report_json({})
        with self.assertRaises(EvidenceValidationError):
            parse_market_report_json({})
        with self.assertRaises(EvidenceValidationError):
            parse_responsive_report_json({})


class TestAggregationEscapingAndRedaction(unittest.TestCase):
    def _sample_modules(self) -> dict[str, dict[str, object]]:
        return {
            "oracle": {
                "implementation_status": "BUILT",
                "standalone_test_status": "PASS",
                "gates": ["G05"],
            },
            "voice": {
                "implementation_status": "PARTIAL",
                "standalone_test_status": "PASS",
                "gates": ["G02"],
            },
            "responsive": {
                "implementation_status": "PLANNED",
                "standalone_test_status": "NOT_RUN",
                "gates": ["G10"],
            },
        }

    def test_missing_external_evidence_keeps_c1_not_run(self) -> None:
        toolkit = parse_toolkit_summary_json(
            {"results": [{"module": "oracle", "execution_status": "PASS", "exit_code": 0}]}
        )
        rep = build_acceptance_report(
            revision="abc1234",
            branch="test/verification-toolkit",
            environment={"python": "3.11"},
            commands=[{"command": "python verification/run_all.py", "exit_code": 0}],
            module_statuses=self._sample_modules(),
            toolkit_summary=toolkit,
        )
        # 1 passing module out of 6 cannot mark complete toolkit as PASS!
        self.assertEqual(rep["evidence_domains"]["standalone_verification_toolkit"]["status"], "INCOMPLETE")
        self.assertEqual(rep["evidence_domains"]["standalone_verification_toolkit"]["declared_scope_status"], "PASS")
        self.assertEqual(rep["complete_toolkit_acceptance"], "INCOMPLETE")
        self.assertEqual(rep["evidence_domains"]["production_allocator_comparison"]["status"], "NOT_RUN")
        self.assertEqual(rep["evidence_domains"]["integrated_postgresql_tests"]["status"], "NOT_RUN")
        self.assertEqual(rep["evidence_domains"]["native_speaker_review"]["status"], "NOT_RUN")
        self.assertEqual(rep["overall_c1_application_acceptance"], "NOT_RUN")
        self.assertEqual(rep["gate_traceability"]["G05"]["standalone_toolkit_status"], "PASS")
        self.assertEqual(rep["gate_traceability"]["G05"]["c1_application_status"], "NOT_RUN")
        self.assertIsNone(rep["latency_metrics"]["p95_ms"])
        self.assertFalse(rep["latency_metrics"]["p95_inferred_from_median"])

    def test_latency_percentile_computed_only_from_real_samples(self) -> None:
        samples = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
        self.assertEqual(compute_nearest_rank_percentile(samples, 50), 500.0)
        self.assertEqual(compute_nearest_rank_percentile(samples, 95), 1000.0)
        self.assertIsNone(compute_nearest_rank_percentile([], 95))

    def test_html_escaping_redaction_and_reproducibility(self) -> None:
        xss_and_secret = (
            "<script>alert('xss')</script> "
            "AIzaSyDUMMYKEYVALUE1234567890123456789012 "
            "postgresql://mandi:supersecret@db.internal:5432/mandivoice "
            "farmer@example.com"
        )
        rep1 = build_acceptance_report(
            revision="rev1",
            branch="test/verification-toolkit",
            environment={"os": "<img onerror=alert(1)>"},
            commands=[{"command": xss_and_secret, "exit_code": 0}],
            module_statuses=self._sample_modules(),
            blockers=[xss_and_secret],
        )
        rep2 = build_acceptance_report(
            revision="rev1",
            branch="test/verification-toolkit",
            environment={"os": "<img onerror=alert(1)>"},
            commands=[{"command": xss_and_secret, "exit_code": 0}],
            module_statuses=self._sample_modules(),
            blockers=[xss_and_secret],
        )
        j1 = render_json_report(rep1)
        j2 = render_json_report(rep2)
        self.assertEqual(j1, j2)

        html_out = render_html_report(rep1)
        md_out = render_markdown_summary(rep1)
        self.assertNotIn("<script>", html_out)
        self.assertIn("&lt;script&gt;", html_out)
        self.assertNotIn("AIzaSyDUMMY", html_out)
        self.assertNotIn("supersecret", html_out)
        self.assertNotIn("farmer@example.com", html_out)
        self.assertIn("[REDACTED_GOOGLE_API_KEY]", html_out)
        self.assertIn("[REDACTED_DB_URI]", md_out)
        self.assertIn("[REDACTED_EMAIL]", html_out)

    def test_redaction_helper_handles_tokens_and_keys(self) -> None:
        raw = "token=mysecretvalue123 gho_abcdefghijklmnopqrstuvwxyz1234567890"
        red = redact_sensitive_text(raw)
        self.assertNotIn("mysecretvalue123", red)
        self.assertNotIn("gho_abcdefghijklmnopqrstuvwxyz", red)


class TestHardenedReportingV2(unittest.TestCase):
    def test_ev02_ev03_all_skipped_contradictory_negative_and_dtd_junit_rejected(self) -> None:
        all_skipped = '<testsuite tests="3" failures="0" errors="0" skipped="3"><testcase name="a"><skipped/></testcase><testcase name="b"><skipped/></testcase><testcase name="c"><skipped/></testcase></testsuite>'
        res_skip = parse_junit_xml(all_skipped)
        self.assertEqual(res_skip["status"], "NOT_RUN")
        self.assertTrue(res_skip["all_skipped"])

        partial_skip = '<testsuite tests="2" failures="0" errors="0" skipped="1"><testcase name="a"/><testcase name="b"><skipped/></testcase></testsuite>'
        self.assertEqual(parse_junit_xml(partial_skip)["status"], "PARTIAL")

        with self.assertRaises(EvidenceValidationError):
            parse_junit_xml('<testsuite tests="-1" failures="0"/>')
        with self.assertRaises(EvidenceValidationError):
            parse_junit_xml('<testsuite tests="2" failures="2" errors="2" skipped="1"/>')
        with self.assertRaises(EvidenceValidationError):
            parse_junit_xml('<testsuite tests="1" failures="0" errors="0"><testcase name="t1"><failure>boom</failure></testcase></testsuite>')
        with self.assertRaises(EvidenceValidationError):
            parse_junit_xml('<!DOCTYPE foo [<!ENTITY xxe "bar">]><testsuite tests="0"/>')

    def test_ev01_ev04_ev05_duplicate_modules_empty_bad_counts_and_stale_revision(self) -> None:
        with self.assertRaises(EvidenceValidationError):
            parse_toolkit_summary_json({"results": []})
        with self.assertRaises(EvidenceValidationError):
            parse_toolkit_summary_json({"results": [{"module": "unknown_mod", "execution_status": "PASS", "exit_code": 0}]})
        with self.assertRaises(EvidenceValidationError):
            parse_toolkit_summary_json(
                {
                    "results": [
                        {"module": "oracle", "execution_status": "PASS", "exit_code": 0},
                        {"module": "oracle", "execution_status": "PASS", "exit_code": 0},
                    ]
                }
            )
        with self.assertRaises(EvidenceValidationError):
            parse_toolkit_summary_json(
                {"results": [{"module": "oracle", "execution_status": "PASS", "exit_code": 1}]}
            )
        with self.assertRaises(EvidenceValidationError):
            parse_oracle_comparison_json({"total_cases": 2, "passed_cases": 2, "failed_cases": 1, "outcomes": [{}, {}]})

        # Stale revision in ingested artifact rejected
        tk_stale = parse_toolkit_summary_json(
            {
                "tested_revision": "old_sha_111",
                "results": [{"module": "oracle", "execution_status": "PASS", "exit_code": 0}],
            }
        )
        with self.assertRaises(EvidenceValidationError):
            build_acceptance_report(
                revision="new_sha_222",
                branch="test/verification-toolkit",
                environment={},
                commands=[],
                module_statuses={"oracle": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G05"]}},
                toolkit_summary=tk_stale,
            )

        # Separate verification_revision vs application_revision succeeds cleanly without forcing identical SHAs (T01)
        tk_ok = parse_toolkit_summary_json(
            {"tested_revision": "tk_sha_1", "results": [{"module": "oracle", "execution_status": "PASS", "exit_code": 0}]}
        )
        orc_ok = parse_oracle_comparison_json(
            {"tested_revision": "app_sha_2", "total_cases": 1, "passed_cases": 1, "failed_cases": 0, "outcomes": [{"case_id": "c1", "passed": True}]}
        )
        sep_rep = build_acceptance_report(
            revision="tk_sha_1",
            verification_revision="tk_sha_1",
            application_revision="app_sha_2",
            branch="test/verification-toolkit",
            environment={},
            commands=[],
            module_statuses={"oracle": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G05"]}},
            toolkit_summary=tk_ok,
            oracle_comparison=orc_ok,
        )
        self.assertEqual(sep_rep["verification_revision"], "tk_sha_1")
        self.assertEqual(sep_rep["application_revision"], "app_sha_2")

    def test_ev06_structured_sensitive_redaction_and_markdown_injection_safety(self) -> None:
        rep = build_acceptance_report(
            revision="rev1",
            branch="test/verification-toolkit",
            environment={
                "authorization": "Bearer super_secret_token_99",
                "session_cookie": "mv_session=xyz",
                "customer_phone": "+919876543210",
            },
            commands=[{"command": "python run.py | <script>alert(1)</script>", "exit_code": 0}],
            module_statuses={"oracle": {"implementation_status": "BUILT", "standalone_test_status": "PASS", "gates": ["G05"]}},
            provider_feasibility={
                "status": "PASS",
                "raw_transcript": "private spoken audio text",
                "private_budget_paise": 1379300,
            },
            blockers=["Pipe | break\n<img src=x onerror=alert(1)>"],
        )
        self.assertEqual(rep["environment"]["authorization"], "[REDACTED]")
        self.assertEqual(rep["environment"]["session_cookie"], "[REDACTED]")
        self.assertEqual(rep["environment"]["customer_phone"], "[REDACTED]")
        self.assertEqual(rep["provider_failure_recovery"]["raw_transcript"], "[REDACTED]")
        self.assertEqual(rep["provider_failure_recovery"]["private_budget_paise"], "[REDACTED]")

        md = render_markdown_summary(rep)
        self.assertNotIn("<img", md)
        self.assertIn("\\|", md)


if __name__ == "__main__":
    unittest.main()
