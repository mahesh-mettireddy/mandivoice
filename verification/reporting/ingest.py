"""Strict evidence ingestion parsers for JUnit XML and verification JSON reports."""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping

KNOWN_TOOLKIT_MODULES = frozenset(
    {"oracle", "voice", "challenges", "market", "reporting", "responsive"}
)
ALLOWED_TOOLKIT_EXEC_STATUSES = frozenset(
    {"PASS", "FAIL", "NOT_IMPLEMENTED", "BLOCKED", "TIMEOUT", "NOT_RUN"}
)
MAX_JUNIT_BYTES = 5_000_000


class EvidenceValidationError(ValueError):
    """Raised when an evidence artifact is malformed or fails schema validation."""


def _strict_int(val: Any, name: str, *, min_value: int = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise EvidenceValidationError(f"{name}: expected strict integer, got {type(val).__name__}")
    if val < min_value:
        raise EvidenceValidationError(f"{name}: value {val} < {min_value}")
    return val


def _strict_nonneg_num(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val < 0:
        raise EvidenceValidationError(f"{name}: expected finite nonnegative number, got {val!r}")
    return float(val)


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
    """Parse Pytest JUnit XML safely with strict count reconciliation and skip handling."""
    if isinstance(source, Path):
        raw_bytes = source.read_bytes()
        if len(raw_bytes) > MAX_JUNIT_BYTES:
            raise EvidenceValidationError(
                f"JUnit XML exceeds {MAX_JUNIT_BYTES} byte limit ({len(raw_bytes)} bytes)"
            )
        xml_text = raw_bytes.decode("utf-8")
    else:
        if not isinstance(source, str):
            raise EvidenceValidationError("JUnit XML input must be Path or str")
        if len(source.encode("utf-8")) > MAX_JUNIT_BYTES:
            raise EvidenceValidationError(f"JUnit XML exceeds {MAX_JUNIT_BYTES} byte limit")
        xml_text = source

    if not xml_text.strip():
        raise EvidenceValidationError("JUnit XML input is empty")
    lowered = xml_text.lstrip()[:512].upper()
    if "<!DOCTYPE" in lowered or "<!ENTITY" in lowered:
        raise EvidenceValidationError("JUnit XML DTD/ENTITY declarations are forbidden")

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

    for s_idx, suite in enumerate(suites):
        try:
            t_tests = int(suite.attrib.get("tests", 0))
            t_fail = int(suite.attrib.get("failures", 0))
            t_err = int(suite.attrib.get("errors", 0))
            t_skip = int(suite.attrib.get("skipped", 0))
        except ValueError as exc:
            raise EvidenceValidationError(f"Non-integer JUnit suite counts: {exc}") from exc
        if min(t_tests, t_fail, t_err, t_skip) < 0:
            raise EvidenceValidationError("Negative JUnit suite count")
        if t_fail + t_err + t_skip > t_tests:
            raise EvidenceValidationError(
                f"Impossible JUnit counts in suite[{s_idx}]: failures({t_fail})+errors({t_err})+skipped({t_skip}) > tests({t_tests})"
            )

        testcases = list(suite.findall("testcase"))
        actual_fail = 0
        actual_err = 0
        actual_skip = 0
        for tc in testcases:
            name = tc.attrib.get("name", "unknown")
            cls = tc.attrib.get("classname", "")
            f_node = tc.find("failure")
            e_node = tc.find("error")
            s_node = tc.find("skipped")
            if f_node is not None:
                actual_fail += 1
                failed_cases.append(
                    {
                        "classname": cls,
                        "name": name,
                        "kind": "failure",
                        "message": f_node.attrib.get("message", "") or (f_node.text or "").strip()[:300],
                    }
                )
            if e_node is not None:
                actual_err += 1
                failed_cases.append(
                    {
                        "classname": cls,
                        "name": name,
                        "kind": "error",
                        "message": e_node.attrib.get("message", "") or (e_node.text or "").strip()[:300],
                    }
                )
            if s_node is not None:
                actual_skip += 1

        if testcases:
            if len(testcases) != t_tests:
                raise EvidenceValidationError(
                    f"Suite[{s_idx}] declared tests={t_tests} != {len(testcases)} <testcase> elements"
                )
            if actual_fail != t_fail or actual_err != t_err or actual_skip != t_skip:
                raise EvidenceValidationError(
                    f"Suite[{s_idx}] declared counts (fail={t_fail}, err={t_err}, skip={t_skip}) do not match testcase tags ({actual_fail}, {actual_err}, {actual_skip})"
                )

        total += t_tests
        failures += t_fail
        errors += t_err
        skipped += t_skip

    passed = total - failures - errors - skipped
    all_skipped = total > 0 and skipped == total and failures == 0 and errors == 0
    if total == 0 or all_skipped:
        status = "NOT_RUN"
    elif failures + errors > 0:
        status = "FAIL"
    elif skipped > 0:
        status = "PARTIAL"
    else:
        status = "PASS"

    return {
        "source_type": "junit_xml",
        "status": status,
        "all_skipped": all_skipped,
        "total": total,
        "passed": passed,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "failed_assertions": failed_cases,
    }


def parse_toolkit_summary_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse output of verification/run_all.py --json strictly."""
    data = _load_json_dict(source, "toolkit_summary")
    results = data.get("results")
    if not isinstance(results, list) or not results:
        raise EvidenceValidationError("toolkit_summary: missing or empty 'results' list")

    seen_modules: set[str] = set()
    cleaned: list[dict[str, Any]] = []
    for idx, item in enumerate(results):
        if not isinstance(item, Mapping):
            raise EvidenceValidationError(f"toolkit_summary.results[{idx}] must be an object")
        mod = item.get("module")
        if not isinstance(mod, str) or mod not in KNOWN_TOOLKIT_MODULES:
            raise EvidenceValidationError(
                f"toolkit_summary.results[{idx}]: unknown module {mod!r}"
            )
        if mod in seen_modules:
            raise EvidenceValidationError(f"toolkit_summary: duplicate module entry {mod!r}")
        seen_modules.add(mod)

        exec_st = item.get("execution_status")
        if not isinstance(exec_st, str) or exec_st not in ALLOWED_TOOLKIT_EXEC_STATUSES:
            raise EvidenceValidationError(
                f"toolkit_summary.{mod}: invalid execution_status {exec_st!r}"
            )
        exit_code = item.get("exit_code")
        if exec_st == "PASS":
            if exit_code is None or _strict_int(exit_code, f"toolkit_summary.{mod}.exit_code") != 0:
                raise EvidenceValidationError(
                    f"toolkit_summary.{mod}: PASS requires exit_code=0, got {exit_code!r}"
                )
        elif exec_st in ("FAIL", "TIMEOUT"):
            if exit_code is not None:
                ec = _strict_int(exit_code, f"toolkit_summary.{mod}.exit_code")
                if ec == 0:
                    raise EvidenceValidationError(
                        f"toolkit_summary.{mod}: {exec_st} cannot have exit_code=0"
                    )
        if item.get("duration_s") is not None:
            _strict_nonneg_num(item["duration_s"], f"toolkit_summary.{mod}.duration_s")
        for cnt_key in ("tests_run", "failures", "errors", "skipped"):
            if item.get(cnt_key) is not None:
                _strict_int(item[cnt_key], f"toolkit_summary.{mod}.{cnt_key}")
        cleaned.append(dict(item))

    out: dict[str, Any] = {"source_type": "toolkit_summary", "results": cleaned}
    if data.get("tested_revision") is not None:
        out["tested_revision"] = str(data["tested_revision"])
    return out


def parse_oracle_comparison_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 1 comparator batch output strictly."""
    data = _load_json_dict(source, "oracle_comparison")
    for k in ("total_cases", "passed_cases", "failed_cases", "outcomes"):
        if k not in data:
            raise EvidenceValidationError(f"oracle_comparison: missing {k!r}")
    total = _strict_int(data["total_cases"], "oracle_comparison.total_cases", min_value=1)
    passed = _strict_int(data["passed_cases"], "oracle_comparison.passed_cases")
    failed = _strict_int(data["failed_cases"], "oracle_comparison.failed_cases")
    if passed + failed != total:
        raise EvidenceValidationError(
            f"oracle_comparison: passed({passed})+failed({failed}) != total({total})"
        )
    if not isinstance(data["outcomes"], list) or len(data["outcomes"]) != total:
        raise EvidenceValidationError("oracle_comparison: outcomes length mismatch")
    return {"source_type": "oracle_comparison", **dict(data)}


def parse_voice_eval_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 2 extraction evaluation report strictly."""
    data = _load_json_dict(source, "voice_eval")
    for k in ("corpus_size", "evaluated_count", "first_pass", "post_clarification", "unsafe_mutation_cases"):
        if k not in data:
            raise EvidenceValidationError(f"voice_eval: missing {k!r}")
    _strict_int(data["corpus_size"], "voice_eval.corpus_size", min_value=1)
    _strict_int(data["evaluated_count"], "voice_eval.evaluated_count", min_value=1)
    _strict_int(data["unsafe_mutation_cases"], "voice_eval.unsafe_mutation_cases")
    if data.get("native_speaker_verified") is True and not data.get("native_reviewer_id"):
        raise EvidenceValidationError("voice_eval: native_speaker_verified requires native_reviewer_id")
    return {"source_type": "voice_eval", **dict(data)}


def parse_challenge_report_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 3 challenge execution validation report strictly."""
    data = _load_json_dict(source, "challenge_report")
    for k in ("total_scenarios", "passed_count", "failed_count", "results"):
        if k not in data:
            raise EvidenceValidationError(f"challenge_report: missing {k!r}")
    total = _strict_int(data["total_scenarios"], "challenge_report.total_scenarios", min_value=1)
    passed = _strict_int(data["passed_count"], "challenge_report.passed_count")
    failed = _strict_int(data["failed_count"], "challenge_report.failed_count")
    if passed + failed > total:
        raise EvidenceValidationError("challenge_report: passed+failed exceeds total_scenarios")
    return {"source_type": "challenge_report", **dict(data)}


def parse_market_report_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 4 market integrity report strictly."""
    data = _load_json_dict(source, "market_report")
    for k in ("snapshot_file", "reference_date", "schema_validity", "source_provenance", "data_freshness"):
        if k not in data:
            raise EvidenceValidationError(f"market_report: missing {k!r}")
    return {"source_type": "market_report", **dict(data)}


def parse_responsive_report_json(source: Path | Mapping[str, Any]) -> dict[str, Any]:
    """Parse Module 6 responsive UI verification report strictly."""
    data = _load_json_dict(source, "responsive_report")
    for k in ("total_checks", "passed_checks", "failed_checks"):
        if k not in data:
            raise EvidenceValidationError(f"responsive_report: missing {k!r}")
    total = _strict_int(data["total_checks"], "responsive_report.total_checks", min_value=1)
    passed = _strict_int(data["passed_checks"], "responsive_report.passed_checks")
    failed = _strict_int(data["failed_checks"], "responsive_report.failed_checks")
    if passed + failed > total:
        raise EvidenceValidationError("responsive_report: passed+failed exceeds total_checks")
    return {"source_type": "responsive_report", **dict(data)}
