"""Validator, AST reference auditor, and revision-bound reconciliation for Frozen Acceptance Obligations."""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Any, Mapping

from verification.integration.evidence import validate_observed_assertion

ACCEPTANCE_DIR = Path(__file__).resolve().parent
VERIFICATION_DIR = ACCEPTANCE_DIR.parent
REPO_ROOT = VERIFICATION_DIR.parent
DEFAULT_OBLIGATIONS_PATH = ACCEPTANCE_DIR / "obligations.json"
DEFAULT_DISPOSITION_PATH = VERIFICATION_DIR / "DISPOSITION_REGISTER.json"

ALL_GATES = tuple(f"G{i:02d}" for i in range(1, 12))
ALLOWED_LAYERS = frozenset({"UNIT", "CONTRACT_API", "POSTGRESQL", "BROWSER", "OPS_SECURITY_LOAD", "MANUAL_HUMAN"})
ALLOWED_OBLIGATION_SCOPES = frozenset({"VERIFICATION_INFRASTRUCTURE_ONLY", "APPLICATION_INTEGRATED", "MANUAL_HUMAN"})
ALLOWED_IMPL_STATUSES = frozenset({"BUILT", "PARTIAL", "PLANNED", "BLOCKED"})
ALLOWED_EXEC_STATUSES = frozenset({"PASS", "FAIL", "NOT_RUN", "BLOCKED"})
ALLOWED_RISKS = frozenset({"P0", "P1", "P2"})
ALLOWED_DISPOSITIONS = frozenset(
    {
        "CONFIRMED_FIXED",
        "CONFIRMED_UNRESOLVED",
        "ALREADY_CORRECT",
        "CONTRACT_CLARIFICATION_REQUIRED",
        "NOT_REPRODUCIBLE",
    }
)


class MatrixValidationError(ValueError):
    """Raised when obligations.json, DISPOSITION_REGISTER.json, or execution evidence fails checks."""


def _ast_symbols(py_path: Path, cache: dict[Path, set[str]]) -> set[str]:
    if py_path not in cache:
        try:
            tree = ast.parse(py_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise MatrixValidationError(f"Failed to parse {py_path}: {exc}") from exc
        syms: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                syms.add(node.name)
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        syms.add(tgt.id)
        # Also record Class.method exact pairs
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        syms.add(f"{node.name}::{sub.name}")
        cache[py_path] = syms
    return cache[py_path]


def _validate_test_reference(
    oid: str,
    layer: str,
    test_ref: str,
    *,
    repo_root: Path,
    ast_cache: dict[Path, set[str]],
) -> None:
    """Verify every semicolon-separated test_ref points to real files/AST symbols or documented .md procedures."""
    refs = [r.strip() for r in test_ref.split(";") if r.strip()]
    if not refs:
        raise MatrixValidationError(f"{oid}: empty test_ref")

    for ref in refs:
        parts = [p.strip() for p in ref.split("::")]
        rel_file = parts[0]
        target_path = (repo_root / rel_file).resolve()
        try:
            target_path.relative_to(repo_root.resolve())
        except ValueError as exc:
            raise MatrixValidationError(f"{oid}: test_ref escapes repo root: {ref!r}") from exc
        if not target_path.is_file():
            raise MatrixValidationError(f"{oid}: referenced file does not exist: {rel_file!r}")

        if layer == "MANUAL_HUMAN":
            if target_path.suffix.casefold() != ".md":
                raise MatrixValidationError(
                    f"{oid}: MANUAL_HUMAN obligation must reference a documented Markdown procedure (.md), got {rel_file!r}"
                )
            continue

        if target_path.suffix == ".py" and len(parts) >= 2:
            syms = _ast_symbols(target_path, ast_cache)
            if len(parts) == 2:
                if parts[1] not in syms:
                    raise MatrixValidationError(f"{oid}: symbol {parts[1]!r} not found in {rel_file!r}")
            elif len(parts) == 3:
                pair = f"{parts[1]}::{parts[2]}"
                if pair not in syms:
                    raise MatrixValidationError(f"{oid}: class/method {pair!r} not found in {rel_file!r}")
            else:
                raise MatrixValidationError(f"{oid}: invalid '::' symbol format in {ref!r}")


def load_and_validate_disposition(path: Path | None = None) -> dict[str, Any]:
    target = path or DEFAULT_DISPOSITION_PATH
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        raise MatrixValidationError(f"Failed to read disposition register: {exc}") from exc
    if not isinstance(data, Mapping):
        raise MatrixValidationError("Disposition register must be a JSON object")
    items = data.get("items")
    if not isinstance(items, list) or not items:
        raise MatrixValidationError("Disposition register must contain non-empty 'items'")

    seen: set[str] = set()
    counts = {k: 0 for k in ALLOWED_DISPOSITIONS}
    for idx, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise MatrixValidationError(f"items[{idx}] must be an object")
        rid = str(item.get("review_id", "")).strip()
        if not rid:
            raise MatrixValidationError(f"items[{idx}]: missing review_id")
        if rid in seen:
            raise MatrixValidationError(f"Duplicate review_id in disposition register: {rid!r}")
        seen.add(rid)
        disp = str(item.get("disposition", "")).strip()
        if disp not in ALLOWED_DISPOSITIONS:
            raise MatrixValidationError(f"{rid}: invalid disposition {disp!r}")
        counts[disp] += 1
        if disp == "CONFIRMED_FIXED" and (not item.get("commit_sha") or not item.get("regression_test")):
            raise MatrixValidationError(f"{rid}: CONFIRMED_FIXED requires commit_sha and regression_test")

    expected_reviews = (
        [f"OR-0{i}" for i in range(1, 7)]
        + [f"VO-0{i}" for i in range(1, 9)]
        + [f"CH-0{i}" for i in range(1, 6)]
        + [f"MK-0{i}" for i in range(1, 7)]
        + [f"EV-0{i}" for i in range(1, 7)]
        + [f"UI-0{i}" for i in range(1, 10)]
        + [f"RUN-0{i}" for i in range(1, 5)]
    )
    missing = sorted(set(expected_reviews) - seen)
    if missing:
        raise MatrixValidationError(f"Disposition register missing review IDs: {missing}")

    return dict(data)


def load_and_validate_obligations(
    path: Path | None = None,
    *,
    repo_root: Path | None = None,
    verify_test_refs: bool = True,
) -> dict[str, Any]:
    target = path or DEFAULT_OBLIGATIONS_PATH
    root = repo_root or REPO_ROOT
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        raise MatrixValidationError(f"Failed to read obligations matrix: {exc}") from exc
    if not isinstance(data, Mapping):
        raise MatrixValidationError("Obligations matrix must be a JSON object")
    rows = data.get("obligations")
    if not isinstance(rows, list) or not rows:
        raise MatrixValidationError("Obligations matrix must contain non-empty 'obligations'")

    seen_ids: set[str] = set()
    gates_covered: set[str] = set()
    impl_counts = {k: 0 for k in ALLOWED_IMPL_STATUSES}
    c1_counts = {k: 0 for k in ALLOWED_EXEC_STATUSES}
    standalone_counts = {k: 0 for k in ALLOWED_EXEC_STATUSES}
    by_layer: dict[str, int] = {k: 0 for k in ALLOWED_LAYERS}
    ast_cache: dict[Path, set[str]] = {}

    for idx, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise MatrixValidationError(f"obligations[{idx}] must be an object")
        oid = str(row.get("obligation_id", "")).strip()
        if not oid:
            raise MatrixValidationError(f"obligations[{idx}]: missing obligation_id")
        if oid in seen_ids:
            raise MatrixValidationError(f"Duplicate obligation_id: {oid!r}")
        seen_ids.add(oid)

        for req_str in ("title", "owner", "required_env", "adapter_dependency", "test_ref"):
            if not isinstance(row.get(req_str), str) or not row[req_str].strip():
                raise MatrixValidationError(f"{oid}: missing non-empty {req_str!r}")

        layer = row.get("layer")
        if layer not in ALLOWED_LAYERS:
            raise MatrixValidationError(f"{oid}: invalid layer {layer!r}")
        by_layer[layer] += 1

        scope = row.get("obligation_scope")
        if scope is not None and scope not in ALLOWED_OBLIGATION_SCOPES:
            raise MatrixValidationError(f"{oid}: invalid obligation_scope {scope!r}")

        if verify_test_refs:
            _validate_test_reference(oid, layer, row["test_ref"], repo_root=root, ast_cache=ast_cache)

        risk = row.get("risk")
        if risk not in ALLOWED_RISKS:
            raise MatrixValidationError(f"{oid}: invalid risk {risk!r}")

        gates = row.get("gates")
        if not isinstance(gates, list) or not gates or any(g not in ALL_GATES for g in gates):
            raise MatrixValidationError(f"{oid}: invalid gates {gates!r}")
        gates_covered.update(gates)

        clauses = row.get("clauses")
        if not isinstance(clauses, list) or not clauses:
            raise MatrixValidationError(f"{oid}: must reference at least one clause")

        assertions = row.get("expected_assertions")
        if not isinstance(assertions, list) or not assertions:
            raise MatrixValidationError(f"{oid}: must declare expected_assertions")

        impl = row.get("implementation_status")
        st_exec = row.get("standalone_test_status")
        c1_exec = row.get("c1_execution_status")
        if impl not in ALLOWED_IMPL_STATUSES:
            raise MatrixValidationError(f"{oid}: invalid implementation_status {impl!r}")
        if st_exec not in ALLOWED_EXEC_STATUSES:
            raise MatrixValidationError(f"{oid}: invalid standalone_test_status {st_exec!r}")
        if c1_exec not in ALLOWED_EXEC_STATUSES:
            raise MatrixValidationError(f"{oid}: invalid c1_execution_status {c1_exec!r}")

        if c1_exec == "PASS" and impl != "BUILT":
            raise MatrixValidationError(f"{oid}: cannot mark c1_execution_status=PASS when implementation_status={impl!r}")
        if c1_exec != "PASS" and not row.get("c1_blocker"):
            raise MatrixValidationError(f"{oid}: non-PASS c1_execution_status requires explicit c1_blocker")
        if st_exec == "PASS" and impl not in ("BUILT", "PARTIAL"):
            raise MatrixValidationError(f"{oid}: standalone_test_status=PASS invalid for implementation_status={impl!r}")

        impl_counts[impl] += 1
        standalone_counts[st_exec] += 1
        c1_counts[c1_exec] += 1

    missing_gates = sorted(set(ALL_GATES) - gates_covered)
    if missing_gates:
        raise MatrixValidationError(f"Obligations matrix missing coverage for gates: {missing_gates}")

    total = len(rows)
    return {
        "schema_version": data.get("schema_version"),
        "docs_freeze_revision": data.get("docs_freeze_revision"),
        "docs_zip_sha256": data.get("docs_zip_sha256"),
        "c1_candidate_status": data.get("c1_candidate_status"),
        "total_obligations": total,
        "by_layer": by_layer,
        "implementation_counts": impl_counts,
        "test_asset_built_pct": round((impl_counts["BUILT"] / total) * 100.0, 2),
        "standalone_execution_counts": standalone_counts,
        "c1_execution_counts": c1_counts,
        "c1_acceptance_pass_pct": round((c1_counts["PASS"] / total) * 100.0, 2),
        "gates_covered": sorted(gates_covered),
        "obligations": rows,
    }


def reconcile_obligations_from_evidence(
    matrix_data: Mapping[str, Any],
    *,
    verification_revision: str,
    application_revision: str | None = None,
    expected_run_id: str | None = None,
    expected_application_service: str = "mandivoice",
    allow_dirty_workspace: bool = False,
    toolkit_summary: Mapping[str, Any],
    mutations_report: Mapping[str, Any] | None = None,
    external_suites: Mapping[str, Mapping[str, Any]],
    manual_evidence: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Derive obligation acceptance counts dynamically using separate toolkit & application revisions.

    Never requires unrelated toolkit & C1 Git SHAs to match; never trusts static
    obligations.json statuses; rejects stale, missing-revision, conflicting-run,
    unrelated-service, and undisclosed dirty-workspace evidence.
    """
    if not isinstance(verification_revision, str) or not verification_revision.strip() or verification_revision.strip() == "UNKNOWN":
        raise MatrixValidationError("verification_revision must be a valid non-empty revision")
    tk_expected = verification_revision.strip()
    app_expected = application_revision.strip() if isinstance(application_revision, str) and application_revision.strip() else None

    tk_rev = str(toolkit_summary.get("tested_revision", "")).strip()
    if not tk_rev or tk_rev != tk_expected:
        raise MatrixValidationError(f"Toolkit evidence revision mismatch: {tk_rev!r} != {tk_expected!r}")
    if toolkit_summary.get("workspace_dirty") is True and not (allow_dirty_workspace and toolkit_summary.get("dirty_workspace_disclosed")):
        raise MatrixValidationError("Toolkit evidence came from undisclosed dirty workspace")

    mod_by_key = {r["module"]: r for r in toolkit_summary.get("results", []) if isinstance(r, Mapping) and "module" in r}
    known_live_ids = {
        str(r.get("live_case_id") or r["obligation_id"]).strip()
        for r in matrix_data["obligations"]
    }

    # Build verified case map across external suite outputs with separate revision, run_id, counts & observed evidence checks
    ext_cases: dict[str, str] = {}
    for suite_name, suite_payload in external_suites.items():
        s_run_id = suite_payload.get("run_id")
        if not isinstance(s_run_id, str) or not s_run_id.strip():
            raise MatrixValidationError(f"External suite {suite_name!r} missing run_id")
        if expected_run_id and s_run_id.strip() != expected_run_id.strip():
            raise MatrixValidationError(
                f"External suite {suite_name!r} run_id conflict: {s_run_id!r} != {expected_run_id!r}"
            )

        if suite_payload.get("verification_workspace_dirty") is True or suite_payload.get("workspace_dirty") is True:
            suite_cases_check = suite_payload.get("cases", [])
            has_live_exec = any(c.get("status") in ("PASS", "FAIL") for c in suite_cases_check)
            misrepresented_clean = suite_payload.get("claimed_clean") is True
            if (has_live_exec or misrepresented_clean) and not (
                allow_dirty_workspace and suite_payload.get("dirty_workspace_disclosed") is True
            ):
                raise MatrixValidationError(
                    f"External suite {suite_name!r}: dirty workspace evidence rejected or misrepresented as clean"
                )

        if suite_payload.get("verification_revision") is not None:
            s_tk_rev = str(suite_payload["verification_revision"]).strip()
            if s_tk_rev != tk_expected:
                raise MatrixValidationError(
                    f"External suite {suite_name!r} toolkit revision mismatch: {s_tk_rev!r} != {tk_expected!r}"
                )

        svc = suite_payload.get("application_service")
        if svc is not None and expected_application_service:
            if str(svc).strip().casefold() != expected_application_service.strip().casefold():
                raise MatrixValidationError(
                    f"External suite {suite_name!r} came from unrelated service {svc!r} (expected {expected_application_service!r})"
                )

        suite_cases = suite_payload.get("cases", [])
        if not isinstance(suite_cases, list):
            raise MatrixValidationError(f"External suite {suite_name!r}: 'cases' must be a list")
        counts_obj = suite_payload.get("counts")
        if isinstance(counts_obj, Mapping):
            actual_total = len(suite_cases)
            actual_passed = sum(1 for c in suite_cases if isinstance(c, Mapping) and c.get("status") == "PASS")
            actual_failed = sum(1 for c in suite_cases if isinstance(c, Mapping) and c.get("status") == "FAIL")
            actual_blocked = sum(1 for c in suite_cases if isinstance(c, Mapping) and c.get("status") == "BLOCKED")
            actual_not_run = sum(1 for c in suite_cases if isinstance(c, Mapping) and c.get("status") == "NOT_RUN")
            declared = {
                "total": counts_obj.get("total"),
                "passed": counts_obj.get("passed"),
                "failed": counts_obj.get("failed"),
                "blocked": counts_obj.get("blocked"),
                "not_run": counts_obj.get("not_run"),
            }
            if (
                declared["total"] != actual_total
                or declared["passed"] != actual_passed
                or declared["failed"] != actual_failed
                or declared["blocked"] != actual_blocked
                or declared["not_run"] != actual_not_run
            ):
                raise MatrixValidationError(
                    f"External suite {suite_name!r}: inconsistent counts {declared!r} vs actual cases"
                )

        has_live_pass_or_fail = any(isinstance(c, Mapping) and c.get("status") in ("PASS", "FAIL") for c in suite_cases)
        s_app_rev = suite_payload.get("application_revision") or suite_payload.get("tested_revision")
        if app_expected or has_live_pass_or_fail:
            s_app_str = str(s_app_rev).strip() if s_app_rev else ""
            if not s_app_str or s_app_str == "UNKNOWN":
                raise MatrixValidationError(f"External suite {suite_name!r}: missing application_revision for live results")
            if app_expected and s_app_str != app_expected:
                raise MatrixValidationError(
                    f"External suite {suite_name!r} application revision mismatch: {s_app_str!r} != {app_expected!r}"
                )
            if has_live_pass_or_fail and (svc is None or str(svc).strip().casefold() != expected_application_service.casefold()):
                raise MatrixValidationError(
                    f"External suite {suite_name!r}: live PASS/FAIL requires verified application_service={expected_application_service!r}"
                )

        seen_local: set[str] = set()
        for c in suite_cases:
            if not isinstance(c, Mapping):
                raise MatrixValidationError(f"External suite {suite_name!r}: case entry must be mapping")
            cid = str(c.get("case_id", "")).strip()
            st = str(c.get("status", "")).strip()
            if not cid or st not in ALLOWED_EXEC_STATUSES:
                raise MatrixValidationError(f"Invalid case entry in {suite_name!r}: {c!r}")
            if cid not in known_live_ids:
                raise MatrixValidationError(f"Unknown case_id {cid!r} in external suite {suite_name!r}")
            if cid in seen_local or cid in ext_cases:
                raise MatrixValidationError(f"Duplicate live case_id {cid!r} across external evidence")
            if c.get("run_id") is not None and str(c["run_id"]).strip() != s_run_id.strip():
                raise MatrixValidationError(f"{suite_name}.{cid}: case run_id {c['run_id']!r} != suite run_id {s_run_id!r}")
            if c.get("application_revision") is not None and app_expected and str(c["application_revision"]).strip() != app_expected:
                raise MatrixValidationError(f"{suite_name}.{cid}: case application_revision mismatch")
            seen_local.add(cid)
            if st == "PASS":
                obs_list = c.get("observed_assertions")
                if not isinstance(obs_list, list) or not obs_list:
                    raise MatrixValidationError(
                        f"{suite_name}.{cid}: PASS without structured observed_assertions rejected (generic descriptions alone are insufficient)"
                    )
                for obs in obs_list:
                    try:
                        validate_observed_assertion(obs, case_id=cid, require_pass=True)
                    except ValueError as exc:
                        raise MatrixValidationError(str(exc)) from exc
                if cid.startswith("COMP-") and (c.get("before_state") is None or c.get("after_state") is None):
                    raise MatrixValidationError(
                        f"{suite_name}.{cid}: commercial transaction PASS requires before_state and after_state"
                    )
            ext_cases[cid] = st

    manual_map = manual_evidence or {}
    c1_counts = {k: 0 for k in ALLOWED_EXEC_STATUSES}
    standalone_counts = {k: 0 for k in ALLOWED_EXEC_STATUSES}
    reconciled_rows: list[dict[str, Any]] = []
    mutations_ok = True if mutations_report is None else bool(mutations_report.get("passed"))

    for row in matrix_data["obligations"]:
        oid = row["obligation_id"]
        layer = row["layer"]
        scope = row.get("obligation_scope") or (
            "MANUAL_HUMAN" if layer == "MANUAL_HUMAN" else "APPLICATION_INTEGRATED"
        )

        # Derive standalone status
        mod_key = row.get("standalone_module_key")
        if mod_key and mod_key in mod_by_key:
            mr = mod_by_key[mod_key]
            derived_standalone = (
                "PASS"
                if mr.get("execution_status") == "PASS"
                and int(mr.get("tests_run", 0)) > 0
                and int(mr.get("failures", 0)) == 0
                and int(mr.get("errors", 0)) == 0
                and int(mr.get("skipped", 0)) == 0
                else ("FAIL" if mr.get("execution_status") in ("FAIL", "TIMEOUT") else "NOT_RUN")
            )
        else:
            derived_standalone = "NOT_RUN"

        # Derive acceptance status strictly by obligation_scope & revision-bound evidence
        live_id = row.get("live_case_id") or oid
        if scope == "VERIFICATION_INFRASTRUCTURE_ONLY":
            derived_c1 = "PASS" if (derived_standalone == "PASS" and mutations_ok) else (
                "FAIL" if (derived_standalone == "FAIL" or not mutations_ok) else "NOT_RUN"
            )
        elif scope == "MANUAL_HUMAN":
            me = manual_map.get(oid)
            if me is not None:
                m_rev = str(me.get("application_revision") or me.get("verification_revision") or me.get("tested_revision") or "").strip()
                if not m_rev or (app_expected and me.get("application_revision") and str(me["application_revision"]).strip() != app_expected) or (me.get("verification_revision") and str(me["verification_revision"]).strip() != tk_expected) or (not me.get("application_revision") and not me.get("verification_revision") and m_rev not in (tk_expected, app_expected or "")):
                    raise MatrixValidationError(f"Manual evidence for {oid} has missing or stale revision: {m_rev!r}")
                m_st = str(me.get("status", "NOT_RUN")).strip()
                if m_st not in ALLOWED_EXEC_STATUSES:
                    raise MatrixValidationError(f"Manual evidence for {oid} has invalid status: {m_st!r}")
                if m_st == "PASS":
                    if not isinstance(me.get("reviewer_id"), str) or not me["reviewer_id"].strip():
                        raise MatrixValidationError(f"{oid}: PASS requires reviewer_id")
                    if not isinstance(me.get("procedure_ref"), str) or not me["procedure_ref"].strip():
                        raise MatrixValidationError(f"{oid}: PASS requires procedure_ref")
                    outcome = me.get("review_outcome")
                    if not isinstance(outcome, str) or not outcome.strip() or any(bad in outcome.casefold() for bad in ("fail", "reject", "not run", "blocked")):
                        raise MatrixValidationError(f"{oid}: PASS requires explicit consistent review_outcome")
                    if oid == "OBL_MANUAL_LIVE_DEPLOY":
                        sel_tgt = str(me.get("selected_target", "")).strip()
                        cloud_st = str(me.get("cloud_deployment_status", "")).strip()
                        if sel_tgt not in ("LOCAL_PG16_SAME_ORIGIN", "CLOUD_RUN_CLOUD_SQL"):
                            raise MatrixValidationError(
                                f"{oid}: PASS requires selected_target in ('LOCAL_PG16_SAME_ORIGIN', 'CLOUD_RUN_CLOUD_SQL')"
                            )
                        if sel_tgt == "LOCAL_PG16_SAME_ORIGIN" and cloud_st != "NOT_RUN":
                            raise MatrixValidationError(
                                f"{oid}: local demo deploy must keep cloud_deployment_status='NOT_RUN', got {cloud_st!r}"
                            )
                        if sel_tgt == "CLOUD_RUN_CLOUD_SQL" and cloud_st != "PASS":
                            raise MatrixValidationError(
                                f"{oid}: cloud target PASS requires explicit cloud_deployment_status='PASS'"
                            )
                    if oid == "OBL_MANUAL_NATIVE_SPEAKER_REVIEW":
                        if not me.get("native_reviewer_id") or me.get("fluent_speaker_verified") is not True:
                            raise MatrixValidationError(f"{oid}: PASS requires native_reviewer_id and fluent_speaker_verified=True")
                    if oid == "OBL_MANUAL_INDEPENDENT_EGM_AND_COUNCIL":
                        if me.get("independent_fresh_context") is not True or me.get("live_audio_executed") is not True:
                            raise MatrixValidationError(f"{oid}: PASS requires independent_fresh_context=True and live_audio_executed=True")
                        ext_models = me.get("external_models_executed")
                        if not isinstance(ext_models, list) or len(ext_models) < 2:
                            raise MatrixValidationError(f"{oid}: PASS requires external_models_executed (>=2 distinct models)")
                derived_c1 = m_st
            else:
                derived_c1 = "NOT_RUN"
        else:
            # APPLICATION_INTEGRATED (never promotes standalone unit tests to C1 execution PASS!)
            derived_c1 = ext_cases.get(live_id, "NOT_RUN")

        standalone_counts[derived_standalone] += 1
        c1_counts[derived_c1] += 1
        reconciled_rows.append(
            {
                "obligation_id": oid,
                "layer": layer,
                "obligation_scope": scope,
                "derived_standalone_status": derived_standalone,
                "derived_c1_status": derived_c1,
            }
        )

    total = len(reconciled_rows)
    app_only_rows = [r for r in reconciled_rows if r["obligation_scope"] != "VERIFICATION_INFRASTRUCTURE_ONLY"]
    app_passed = sum(1 for r in app_only_rows if r["derived_c1_status"] == "PASS")
    return {
        "verification_revision": tk_expected,
        "application_revision": app_expected,
        "tested_revision": app_expected or tk_expected,
        "run_id": expected_run_id,
        "total_obligations": total,
        "application_and_manual_total": len(app_only_rows),
        "application_and_manual_passed": app_passed,
        "derived_from_execution_evidence": True,
        "standalone_execution_counts": standalone_counts,
        "c1_execution_counts": c1_counts,
        "c1_acceptance_pass_pct": round((app_passed / len(app_only_rows)) * 100.0, 2) if app_only_rows else 0.0,
        "obligations": reconciled_rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Frozen Acceptance Obligations & Disposition Register.")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary.")
    args = parser.parse_args(argv)

    disp = load_and_validate_disposition()
    mat = load_and_validate_obligations()
    summary = {
        "disposition_total": disp["total_review_items"],
        "disposition_confirmed_fixed": disp["summary"]["CONFIRMED_FIXED"],
        "total_obligations": mat["total_obligations"],
        "implementation_counts": mat["implementation_counts"],
        "test_asset_built_pct": mat["test_asset_built_pct"],
        "c1_execution_counts": mat["c1_execution_counts"],
        "c1_acceptance_pass_pct": mat["c1_acceptance_pass_pct"],
        "gates_covered": mat["gates_covered"],
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Disposition: {summary['disposition_confirmed_fixed']}/{summary['disposition_total']} CONFIRMED_FIXED | "
            f"Obligations: {summary['total_obligations']} across {len(summary['gates_covered'])}/11 gates | "
            f"Built Assets: {summary['implementation_counts']['BUILT']}/{summary['total_obligations']} ({summary['test_asset_built_pct']}%) | "
            f"C1 Acceptance Pass (declared baseline): {summary['c1_execution_counts']['PASS']}/{summary['total_obligations']} ({summary['c1_acceptance_pass_pct']}%)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
