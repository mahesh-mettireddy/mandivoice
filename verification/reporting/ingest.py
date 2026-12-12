"""Strict evidence ingestion parsers for JUnit XML and verification JSON reports."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping


class EvidenceValidationError(ValueError):
    """Raised when an evidence artifact is malformed or fails schema validation."""


def _load_json_dict(source: Path | Mapping[str, Any], label: str) -> Mapping[str, Any]:
    if isinstance(source, Mapping):
        return source
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except Exception as exc:
        raise EvidenceValidationError(f"{label}: invalid JSON ({exc})") from exc
    if not isinstance(data, Mapping):
        raise EvidenceValidationError(f"{label}: expected JSON object")
    return data


def parse_junit_xml(source: Path | str) -> dict[str, Any]:
    """Parse Pytest JUnit XML safely and extract counts and failed assertion details."""
    xml_text = source.read_text(encoding="utf-8") if isinstance(source, Path) else source
    if not isinstance(xml_text, str) or not xml_text.strip():
        raise EvidenceValidationError("JUnit XML input is empty")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise EvidenceValidationError(f"Malformed JUnit XML: {exc}") from exc

    if root.tag == "testsuite":
        suites = [root]
    elif root.tag == "testsuites":
        suites = list(root.findall("testsuite"))
    else:
        raise EvidenceValidationError(f"Unexpected JUnit root tag: {root.tag!r}")

    if not suites:
        raise EvidenceValidationError("JUnit XML contains no <testsuite> elements")

    total = 0
    failures = 0
    errors = 0
    skipped = 0
    failed_cases: list[dict[str, str]] = []

    for suite in suites:
        try:
            t_tests = int(suite.attrib.get("tests", 0))
            t_fail = int(suite.attrib.get("failures", 0))
            t_err = int(suite.attrib.get("errors", 0))
            t_skip = int(suite.attrib.get("skipped", 0))
        except ValueError as exc:
            raise EvidenceValidationError(f"Non-integer JUnit suite counts: {exc}") from exc
        if min(t_tests, t_fail, t_err, t_skip) < 0:
            raise EvidenceValidationError("Negative JUnit suite count")
        total += t_tests
        failures += t_fail
        errors += t_err
        skipped += t_skip

        for tc in suite.findall("testcase"):
            name = tc.attrib.get("name", "unknown")
            cls = tc.attrib.get("classname", "")
            for tag in ("failure", "error"):
                node = tc.find(tag)
                if node is not None:
                    failed_cases.append(
                        {
                            "classname": cls,
                            "name": name,
                            "kind": tag,
                            "message": node.attrib.get("message", "") or (node.text or "").strip()[:300],
                        }
                    )

    passed = max(0, total - failures - errors - skipped)
    status = "PASS" if (total > 0 and failures == 0 and errors == 0) else ("FAIL" if (failures + errors) > 0 else "NOT_RUN")
    return {
        "source_type": "junit_xml",
        "status": status,
        "total": total,
        "passed": passed,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "failed_assertions": failed_cases,
    }


def parse_toolkit_summary_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse output of verification/run_all.py --json."""
    data = _load_json_dict(source, "toolkit_summary")
    results = data.get("results")
    if not isinstance(results, list):
        raise EvidenceValidationError("toolkit_summary: missing 'results' list")
    for idx, item in enumerate(results):
        if not isinstance(item, Mapping) or "module" not in item or "execution_status" not in item:
            raise EvidenceValidationError(f"toolkit_summary.results[{idx}] malformed")
    return {"source_type": "toolkit_summary", "results": [dict(r) for r in results]}


def parse_oracle_comparison_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 1 comparator batch output."""
    data = _load_json_dict(source, "oracle_comparison")
    for k in ("total_cases", "passed_cases", "failed_cases", "outcomes"):
        if k not in data:
            raise EvidenceValidationError(f"oracle_comparison: missing {k!r}")
    if isinstance(data["total_cases"], bool) or not isinstance(data["total_cases"], int):
        raise EvidenceValidationError("oracle_comparison.total_cases must be int")
    return {"source_type": "oracle_comparison", **dict(data)}


def parse_voice_eval_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 2 extraction evaluation report."""
    data = _load_json_dict(source, "voice_eval")
    for k in ("corpus_size", "evaluated_count", "first_pass", "post_clarification", "unsafe_mutation_cases"):
        if k not in data:
            raise EvidenceValidationError(f"voice_eval: missing {k!r}")
    if data.get("native_speaker_verified") is True and not data.get("native_reviewer_id"):
        raise EvidenceValidationError("voice_eval: native_speaker_verified requires native_reviewer_id")
    return {"source_type": "voice_eval", **dict(data)}


def parse_challenge_report_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 3 challenge execution validation report."""
    data = _load_json_dict(source, "challenge_report")
    for k in ("total_scenarios", "passed_count", "failed_count", "results"):
        if k not in data:
            raise EvidenceValidationError(f"challenge_report: missing {k!r}")
    return {"source_type": "challenge_report", **dict(data)}


def parse_market_report_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 4 market integrity report."""
    data = _load_json_dict(source, "market_report")
    for k in ("snapshot_file", "reference_date", "schema_validity", "source_provenance", "data_freshness"):
        if k not in data:
            raise EvidenceValidationError(f"market_report: missing {k!r}")
    return {"source_type": "market_report", **dict(data)}


def parse_responsive_report_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 6 responsive UI verification report."""
    data = _load_json_dict(source, "responsive_report")
    for k in ("total_checks", "passed_checks", "failed_checks"):
        if k not in data:
            raise EvidenceValidationError(f"responsive_report: missing {k!r}")
    return {"source_type": "responsive_report", **dict(data)}
