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
          <testsuite name="pg16" tests="4" failures="0" errors="0" skipped="1">
            <testcase classname="test_pg" name="test_race_1"/>
            <testcase classname="test_pg" name="test_race_2"/>
          </testsuite>
        </testsuites>"""
        parsed_ok = parse_junit_xml(ok_xml)
        self.assertEqual(parsed_ok["status"], "PASS")
        self.assertEqual(parsed_ok["total"], 4)
        self.assertEqual(parsed_ok["passed"], 3)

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
        self.assertEqual(rep["evidence_domains"]["standalone_verification_toolkit"]["status"], "PASS")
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


if __name__ == "__main__":
    unittest.main()
