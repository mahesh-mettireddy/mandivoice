"""Acceptance evidence aggregation, strict status separation, and redaction (B16/C15)."""

from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

from verification.reporting.ingest import EvidenceValidationError

ALLOWED_IMPL_STATUSES = frozenset({"BUILT", "PARTIAL", "PLANNED", "BLOCKED"})
ALLOWED_EXEC_STATUSES = frozenset({"PASS", "FAIL", "NOT_RUN"})
ALL_GATES = tuple(f"G{i:02d}" for i in range(1, 12))

_SECRET_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"AIza[0-9A-Za-z\-_]{35}"), "[REDACTED_GOOGLE_API_KEY]"),
    (re.compile(r"(?:AKIA|ASIA|AROA)[A-Z0-9]{16}"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36}|github_pat_[A-Za-z0-9_]{20,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"(?:postgres|postgresql|mysql|redis)://[^/\s:@]+:[^/\s@]+@"), "[REDACTED_DB_URI]@"),
    (re.compile(r"(?i)(password|secret|api_key|token)\s*[:=]\s*['\"]?[^\s'\";,]{6,}['\"]?"), r"\1=[REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
)


def redact_sensitive_text(text: str) -> str:
    """Redact potential credentials, DB connection passwords, and personal emails."""
    out = text
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_sensitive_text(obj)
    if isinstance(obj, list):
        return [_redact_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _redact_obj(v) for k, v in obj.items()}
    return obj


def compute_nearest_rank_percentile(samples_ms: Sequence[float | int], percentile: int) -> float | None:
    """Compute exact nearest-rank percentile ONLY from actual supplied samples."""
    if not samples_ms:
        return None
    if percentile <= 0 or percentile > 100:
        raise EvidenceValidationError(f"Invalid percentile: {percentile}")
    cleaned: list[float] = []
    for s in samples_ms:
        if isinstance(s, bool) or not isinstance(s, (int, float)) or not math.isfinite(s) or s < 0:
            raise EvidenceValidationError(f"Invalid latency sample: {s!r}")
        cleaned.append(float(s))
    cleaned.sort()
    rank = max(1, math.ceil((percentile / 100.0) * len(cleaned)))
    return round(cleaned[rank - 1], 2)


def build_acceptance_report(
    *,
    revision: str,
    branch: str,
    environment: Mapping[str, Any],
    commands: Sequence[Mapping[str, Any]],
    module_statuses: Mapping[str, Mapping[str, Any]],
    toolkit_summary: Mapping[str, Any] | None = None,
    junit_pg_integration: Mapping[str, Any] | None = None,
    oracle_comparison: Mapping[str, Any] | None = None,
    voice_eval: Mapping[str, Any] | None = None,
    challenge_report: Mapping[str, Any] | None = None,
    market_report: Mapping[str, Any] | None = None,
    responsive_report: Mapping[str, Any] | None = None,
    provider_feasibility: Mapping[str, Any] | None = None,
    native_speaker_review: Mapping[str, Any] | None = None,
    deployment_verification: Mapping[str, Any] | None = None,
    latency_samples_ms: Sequence[float | int] | None = None,
    limitations: Sequence[str] = (),
    blockers: Sequence[str] = (),
) -> dict[str, Any]:
    """Assemble consolidated acceptance evidence while strictly prohibiting fabricated success."""
    # Validate module implementation vs execution statuses
    normalized_modules: dict[str, dict[str, Any]] = {}
    for mod_key, meta in module_statuses.items():
        impl = str(meta.get("implementation_status", "PLANNED"))
        exec_st = str(meta.get("standalone_test_status", "NOT_RUN"))
        if impl not in ALLOWED_IMPL_STATUSES:
            raise EvidenceValidationError(f"{mod_key}: invalid implementation_status {impl!r}")
        if exec_st not in ALLOWED_EXEC_STATUSES:
            raise EvidenceValidationError(f"{mod_key}: invalid standalone_test_status {exec_st!r}")
        normalized_modules[mod_key] = dict(meta)

    # Separate 7 verification domains (Section 33)
    toolkit_exec = "NOT_RUN"
    toolkit_counts = {"total": 0, "passed": 0, "failed": 0}
    if toolkit_summary is not None:
        res_list = toolkit_summary.get("results", [])
        toolkit_counts["total"] = len(res_list)
        toolkit_counts["passed"] = sum(1 for r in res_list if r.get("execution_status") == "PASS")
        toolkit_counts["failed"] = sum(1 for r in res_list if r.get("execution_status") == "FAIL")
        if toolkit_counts["failed"] > 0:
            toolkit_exec = "FAIL"
        elif toolkit_counts["passed"] > 0:
            toolkit_exec = "PASS"

    prod_oracle_status = "NOT_RUN"
    if oracle_comparison is not None:
        prod_oracle_status = "PASS" if oracle_comparison["failed_cases"] == 0 and oracle_comparison["total_cases"] > 0 else "FAIL"

    pg_status = junit_pg_integration["status"] if junit_pg_integration is not None else "NOT_RUN"
    provider_status = str(provider_feasibility.get("status", "NOT_RUN")) if provider_feasibility else "NOT_RUN"
    native_status = str(native_speaker_review.get("status", "NOT_RUN")) if native_speaker_review else "NOT_RUN"
    browser_status = (
        ("PASS" if responsive_report["failed_checks"] == 0 and responsive_report["total_checks"] > 0 else "FAIL")
        if responsive_report and responsive_report.get("browser_executed")
        else "NOT_RUN"
    )
    deploy_status = str(deployment_verification.get("status", "NOT_RUN")) if deployment_verification else "NOT_RUN"

    evidence_domains = {
        "standalone_verification_toolkit": {"status": toolkit_exec, **toolkit_counts},
        "production_allocator_comparison": {"status": prod_oracle_status},
        "integrated_postgresql_tests": {
            "status": pg_status,
            "counts": (
                {
                    "total": junit_pg_integration["total"],
                    "passed": junit_pg_integration["passed"],
                    "failures": junit_pg_integration["failures"],
                    "errors": junit_pg_integration["errors"],
                }
                if junit_pg_integration
                else None
            ),
        },
        "provider_feasibility_testing": {"status": provider_status},
        "native_speaker_review": {"status": native_status},
        "real_browser_verification": {"status": browser_status},
        "actual_deployment_verification": {"status": deploy_status},
    }

    # Gate G01-G11 traceability (application acceptance cannot be PASS from toolkit alone!)
    gate_matrix: dict[str, dict[str, Any]] = {}
    for g in ALL_GATES:
        covering_mods = [
            k for k, m in normalized_modules.items() if g in m.get("gates", [])
        ]
        toolkit_for_gate = (
            "PASS"
            if covering_mods and all(normalized_modules[k].get("standalone_test_status") == "PASS" for k in covering_mods)
            else ("FAIL" if any(normalized_modules[k].get("standalone_test_status") == "FAIL" for k in covering_mods) else "NOT_RUN")
        )
        c1_app_status = "NOT_RUN"
        if challenge_report is not None:
            # Only reflect live challenge execution if supplied
            pass_ids = {
                r["scenario_id"]
                for r in challenge_report.get("results", [])
                if r.get("validated_status") == "PASS"
            }
            fail_ids = {
                r["scenario_id"]
                for r in challenge_report.get("results", [])
                if r.get("validated_status") == "FAIL"
            }
            if fail_ids:
                c1_app_status = "FAIL"
            elif pass_ids:
                c1_app_status = "PARTIAL_EVIDENCE"

        gate_matrix[g] = {
            "toolkit_modules": covering_mods,
            "standalone_toolkit_status": toolkit_for_gate,
            "c1_application_status": c1_app_status,
        }

    # Honest latency metrics: never infer p95 from median!
    latency_metrics: dict[str, Any]
    if latency_samples_ms:
        latency_metrics = {
            "sample_count": len(latency_samples_ms),
            "median_ms": compute_nearest_rank_percentile(latency_samples_ms, 50),
            "p95_ms": compute_nearest_rank_percentile(latency_samples_ms, 95),
            "max_ms": max(float(x) for x in latency_samples_ms),
            "p95_inferred_from_median": False,
        }
    else:
        latency_metrics = {
            "sample_count": 0,
            "median_ms": None,
            "p95_ms": None,
            "max_ms": None,
            "p95_inferred_from_median": False,
        }

    voice_metrics = None
    if voice_eval is not None:
        voice_metrics = {
            "corpus_size": voice_eval["corpus_size"],
            "evaluated_count": voice_eval["evaluated_count"],
            "first_pass_accuracy": voice_eval["first_pass"].get("accuracy"),
            "post_clarification_accuracy": voice_eval["post_clarification"].get("accuracy"),
            "unsafe_mutation_cases": voice_eval["unsafe_mutation_cases"],
            "fixture_provenance": "SYNTHETIC_UNREVIEWED",
            "fluent_speaker_reviewed": native_status == "PASS",
        }

    failed_assertions: list[dict[str, Any]] = []
    if junit_pg_integration:
        failed_assertions.extend(junit_pg_integration.get("failed_assertions", []))

    default_limitations = [
        "Standalone verification toolkit checks do NOT establish C1 application acceptance across G01-G11.",
        "Voice corpus fixtures are synthetic until fluent Hindi/Telugu native-speaker review is recorded.",
    ]
    all_limitations = list(dict.fromkeys([*default_limitations, *limitations]))

    all_external_not_run = all(
        evidence_domains[k]["status"] == "NOT_RUN"
        for k in (
            "production_allocator_comparison",
            "integrated_postgresql_tests",
            "provider_feasibility_testing",
            "native_speaker_review",
            "real_browser_verification",
            "actual_deployment_verification",
        )
    )
    overall_c1_acceptance = "NOT_RUN" if all_external_not_run else "PARTIAL_OR_IN_PROGRESS"

    report = {
        "schema_version": "1.0",
        "tested_revision": revision,
        "verification_branch": branch,
        "environment": dict(environment),
        "commands": [dict(c) for c in commands],
        "overall_c1_application_acceptance": overall_c1_acceptance,
        "evidence_domains": evidence_domains,
        "modules": normalized_modules,
        "gate_traceability": gate_matrix,
        "fixture_provenance": {
            "oracle_golden": "FICTIONAL_REFERENCE_C08",
            "voice_corpus": "SYNTHETIC_UNREVIEWED_NON_NATIVE",
            "market_snapshot": (
                market_report["source_provenance"]
                if market_report
                else "GENUINE_AGMARKNET_SNAPSHOT_NOT_INGESTED"
            ),
        },
        "voice_metrics": voice_metrics,
        "latency_metrics": latency_metrics,
        "failed_assertions": failed_assertions,
        "provider_failure_recovery": provider_feasibility,
        "known_limitations": all_limitations,
        "outstanding_blockers": list(blockers),
    }
    return _redact_obj(report)
