"""Validator and traceability metrics for Frozen Acceptance Obligations & Disposition Register."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

ACCEPTANCE_DIR = Path(__file__).resolve().parent
VERIFICATION_DIR = ACCEPTANCE_DIR.parent
DEFAULT_OBLIGATIONS_PATH = ACCEPTANCE_DIR / "obligations.json"
DEFAULT_DISPOSITION_PATH = VERIFICATION_DIR / "DISPOSITION_REGISTER.json"

ALL_GATES = tuple(f"G{i:02d}" for i in range(1, 12))
ALLOWED_LAYERS = frozenset({"UNIT", "CONTRACT_API", "POSTGRESQL", "BROWSER", "OPS_SECURITY_LOAD", "MANUAL_HUMAN"})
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
    """Raised when obligations.json or DISPOSITION_REGISTER.json fails schema/invariant checks."""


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


def load_and_validate_obligations(path: Path | None = None) -> dict[str, Any]:
    target = path or DEFAULT_OBLIGATIONS_PATH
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
            f"C1 Acceptance Pass: {summary['c1_execution_counts']['PASS']}/{summary['total_obligations']} ({summary['c1_acceptance_pass_pct']}%)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
