"""Acceptance evidence aggregation, fail-closed status separation, and structured redaction (B16/C15)."""

from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

from verification.reporting.ingest import KNOWN_TOOLKIT_MODULES, EvidenceValidationError

ALLOWED_IMPL_STATUSES = frozenset({"BUILT", "PARTIAL", "PLANNED", "BLOCKED"})
ALLOWED_EXEC_STATUSES = frozenset({"PASS", "FAIL", "NOT_RUN"})
ALL_GATES = tuple(f"G{i:02d}" for i in range(1, 12))

_SECRET_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"AIza[0-9A-Za-z\-_]{35}"), "[REDACTED_GOOGLE_API_KEY]"),
    (re.compile(r"(?:AKIA|ASIA|AROA)[A-Z0-9]{16}"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36}|github_pat_[A-Za-z0-9_]{20,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"(?:postgres|postgresql|mysql|redis)://[^/\s:@]+:[^/\s@]+@"), "[REDACTED_DB_URI]@"),
    (re.compile(r"(?i)(password|passwd|secret|api_key|apikey|token|cookie|session_id)\s*[:=]\s*['\"]?[^\s'\";,]{4,}['\"]?"), r"\1=[REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\d)(?:\+91[-\s]?)?[6-9]\d{9}(?!\d)"), "[REDACTED_PHONE]"),
)

_SENSITIVE_KEY_SUBSTRINGS = (
    "password",
    "passwd",
    "secret",
    "api_key",
    "apikey",
    "authorization",
    "bearer",
    "cookie",
    "private_key",
    "credential",
    "connection_string",
    "dsn",
    "token",
    "phone",
    "mobile",
    "email",
    "raw_transcript",
    "private_budget",
    "budget_paise",
)


def redact_sensitive_text(text: str) -> str:
    """Redact potential credentials, bearer tokens, DB passwords, emails, and phone numbers."""
    out = text
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _is_sensitive_key(key: str) -> bool:
    lk = key.strip().casefold()
    return any(tok in lk for tok in _SENSITIVE_KEY_SUBSTRINGS)


def _redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_sensitive_text(obj)
    if isinstance(obj, list):
        return [_redact_obj(x) for x in obj]
    if isinstance(obj, dict):
        redacted: dict[str, Any] = {}
        for k, v in obj.items():
            if isinstance(k, str) and _is_sensitive_key(k):
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = _redact_obj(v)
        return redacted
    return obj


def compute_nearest_rank_percentile(samples_ms: Sequence[float | int], percentile: int) -> float | None:
    """Compute exact nearest-rank percentile ONLY from actual supplied samples."""
    if not samples_ms:
        return None
    if isinstance(percentile, bool) or not isinstance(percentile, int) or percentile <= 0 or percentile > 100:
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
    verification_revision: str | None = None,
    application_revision: str | None = None,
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
    """Assemble fail-closed consolidated acceptance evidence."""
    if not isinstance(revision, str) or not revision.strip():
        raise EvidenceValidationError("revision must be a non-empty string")
    if not isinstance(branch, str) or not branch.strip():
        raise EvidenceValidationError("branch must be a non-empty string")

    # Validate module implementation vs execution statuses
    normalized_modules: dict[str, dict[str, Any]] = {}
    for mod_key, meta in module_statuses.items():
        if mod_key not in KNOWN_TOOLKIT_MODULES:
            raise EvidenceValidationError(f"Unknown module key in module_statuses: {mod_key!r}")
        impl = str(meta.get("implementation_status", "PLANNED"))
        exec_st = str(meta.get("standalone_test_status", "NOT_RUN"))
        if impl not in ALLOWED_IMPL_STATUSES:
            raise EvidenceValidationError(f"{mod_key}: invalid implementation_status {impl!r}")
        if exec_st not in ALLOWED_EXEC_STATUSES:
            raise EvidenceValidationError(f"{mod_key}: invalid standalone_test_status {exec_st!r}")
        normalized_modules[mod_key] = dict(meta)

    # Check revision consistency separately for verification toolkit vs C1 application artifacts (T01)
    expected_toolkit_rev = (verification_revision or revision).strip()
    expected_app_rev = (application_revision or revision).strip()
    if toolkit_summary and toolkit_summary.get("tested_revision") is not None:
        tk_rev = str(toolkit_summary["tested_revision"]).strip()
        if tk_rev and tk_rev != expected_toolkit_rev:
            raise EvidenceValidationError(
                f"Stale toolkit revision mismatch in toolkit_summary: {tk_rev!r} != {expected_toolkit_rev!r}"
            )
    for label, artifact in (
        ("oracle_comparison", oracle_comparison),
        ("challenge_report", challenge_report),
        ("responsive_report", responsive_report),
    ):
        if artifact and artifact.get("tested_revision") is not None:
            art_rev = str(artifact["tested_revision"]).strip()
            if art_rev and art_rev != expected_app_rev:
                raise EvidenceValidationError(
                    f"Stale application revision mismatch in {label}: {art_rev!r} != target {expected_app_rev!r}"
                )

    # Validate commands shape
    validated_cmds: list[dict[str, Any]] = []
    for idx, c in enumerate(commands):
        cmd_str = c.get("command")
        if not isinstance(cmd_str, str) or not cmd_str.strip():
            raise EvidenceValidationError(f"commands[{idx}].command must be non-empty string")
        ec = c.get("exit_code")
        if ec is not None and (isinstance(ec, bool) or not isinstance(ec, int)):
            raise EvidenceValidationError(f"commands[{idx}].exit_code must be int")
        validated_cmds.append(dict(c))

    # Toolkit status: strictly distinguish declared-scope pass vs complete 6-module acceptance!
    complete_toolkit_status = "NOT_RUN"
    declared_scope_status = "NOT_RUN"
    declared_modules: list[str] = []
    missing_toolkit_modules = sorted(KNOWN_TOOLKIT_MODULES)
    toolkit_counts = {"total": 0, "passed": 0, "failed": 0, "not_implemented": 0}
    if toolkit_summary is not None:
        res_list = toolkit_summary.get("results", [])
        declared_modules = [r["module"] for r in res_list]
        missing_toolkit_modules = sorted(KNOWN_TOOLKIT_MODULES - set(declared_modules))
        toolkit_counts["total"] = len(res_list)
        toolkit_counts["passed"] = sum(1 for r in res_list if r.get("execution_status") == "PASS")
        toolkit_counts["failed"] = sum(
            1 for r in res_list if r.get("execution_status") in ("FAIL", "TIMEOUT", "BLOCKED")
        )
        toolkit_counts["not_implemented"] = sum(
            1 for r in res_list if r.get("execution_status") in ("NOT_IMPLEMENTED", "NOT_RUN")
        )

        if toolkit_counts["failed"] > 0:
            declared_scope_status = "FAIL"
            complete_toolkit_status = "FAIL"
        elif toolkit_counts["passed"] > 0 and toolkit_counts["not_implemented"] == 0:
            declared_scope_status = "PASS"
            if not missing_toolkit_modules and toolkit_counts["passed"] == len(KNOWN_TOOLKIT_MODULES):
                complete_toolkit_status = "PASS"
            else:
                complete_toolkit_status = "INCOMPLETE"
        elif toolkit_counts["passed"] > 0:
            declared_scope_status = "PARTIAL"
            complete_toolkit_status = "INCOMPLETE"

    prod_oracle_status = "NOT_RUN"
    if oracle_comparison is not None:
        prod_oracle_status = (
            "PASS"
            if oracle_comparison["failed_cases"] == 0
            and oracle_comparison["total_cases"] > 0
            and oracle_comparison.get("all_required_present", True)
            else "FAIL"
        )

    pg_status = junit_pg_integration["status"] if junit_pg_integration is not None else "NOT_RUN"
    provider_status = (
        str(provider_feasibility.get("status", "NOT_RUN")) if provider_feasibility else "NOT_RUN"
    )
    native_status = (
        str(native_speaker_review.get("status", "NOT_RUN")) if native_speaker_review else "NOT_RUN"
    )
    if responsive_report and responsive_report.get("browser_executed"):
        if responsive_report["failed_checks"] > 0:
            browser_status = "FAIL"
        elif responsive_report.get("partial_coverage") or responsive_report.get("missing_combinations"):
            browser_status = "PARTIAL"
        elif responsive_report["passed_checks"] > 0:
            browser_status = "PASS"
        else:
            browser_status = "NOT_RUN"
    else:
        browser_status = "NOT_RUN"
    deploy_status = (
        str(deployment_verification.get("status", "NOT_RUN")) if deployment_verification else "NOT_RUN"
    )

    evidence_domains = {
        "standalone_verification_toolkit": {
            "status": complete_toolkit_status,
            "complete_toolkit_status": complete_toolkit_status,
            "declared_scope_status": declared_scope_status,
            "declared_modules": declared_modules,
            "missing_modules": missing_toolkit_modules,
            **toolkit_counts,
        },
        "production_allocator_comparison": {"status": prod_oracle_status},
        "integrated_postgresql_tests": {
            "status": pg_status,
            "counts": (
                {
                    "total": junit_pg_integration["total"],
                    "passed": junit_pg_integration["passed"],
                    "failures": junit_pg_integration["failures"],
                    "errors": junit_pg_integration["errors"],
                    "skipped": junit_pg_integration["skipped"],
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

    # Gate G01-G11 traceability (application acceptance fail-closed!)
    gate_matrix: dict[str, dict[str, Any]] = {}
    for g in ALL_GATES:
        covering_mods = [
            k for k, m in normalized_modules.items() if g in m.get("gates", [])
        ]
        if not covering_mods:
            toolkit_for_gate = "NOT_RUN"
        elif any(normalized_modules[k].get("standalone_test_status") == "FAIL" for k in covering_mods):
            toolkit_for_gate = "FAIL"
        elif all(
            normalized_modules[k].get("standalone_test_status") == "PASS"
            and normalized_modules[k].get("implementation_status") == "BUILT"
            for k in covering_mods
        ):
            toolkit_for_gate = "PASS"
        else:
            toolkit_for_gate = "PARTIAL"

        c1_app_status = "NOT_RUN"
        if challenge_report is not None:
            fail_ids = {
                r["scenario_id"]
                for r in challenge_report.get("results", [])
                if r.get("validated_status") == "FAIL"
            }
            pass_ids = {
                r["scenario_id"]
                for r in challenge_report.get("results", [])
                if r.get("validated_status") == "PASS"
            }
            if fail_ids:
                c1_app_status = "FAIL"
            elif pass_ids and challenge_report.get("suite_accepted"):
                c1_app_status = "PASS"
            elif pass_ids:
                c1_app_status = "PARTIAL"

        gate_matrix[g] = {
            "toolkit_modules": covering_mods,
            "standalone_toolkit_status": toolkit_for_gate,
            "c1_application_status": c1_app_status,
        }

    # Honest latency metrics: never infer p95 from median!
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

    external_keys = (
        "production_allocator_comparison",
        "integrated_postgresql_tests",
        "provider_feasibility_testing",
        "native_speaker_review",
        "real_browser_verification",
        "actual_deployment_verification",
    )
    ext_statuses = [evidence_domains[k]["status"] for k in external_keys]
    if any(st == "FAIL" for st in ext_statuses) or complete_toolkit_status == "FAIL":
        overall_c1_acceptance = "FAIL"
    elif all(st == "NOT_RUN" for st in ext_statuses):
        overall_c1_acceptance = "NOT_RUN"
    elif (
        complete_toolkit_status == "PASS"
        and all(st == "PASS" for st in ext_statuses)
        and all(g["c1_application_status"] == "PASS" for g in gate_matrix.values())
    ):
        overall_c1_acceptance = "PASS"
    else:
        overall_c1_acceptance = "PARTIAL"

    report = {
        "schema_version": "1.1",
        "tested_revision": revision,
        "verification_revision": expected_toolkit_rev,
        "application_revision": application_revision,
        "verification_branch": branch,
        "environment": dict(environment),
        "commands": validated_cmds,
        "complete_toolkit_acceptance": complete_toolkit_status,
        "declared_scope_toolkit_status": declared_scope_status,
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
