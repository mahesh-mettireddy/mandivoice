"""Fail-closed full C1 acceptance orchestrator driven by validated execution evidence (B8-B9)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from verification.acceptance.matrix import (
    load_and_validate_disposition,
    load_and_validate_obligations,
    reconcile_obligations_from_evidence,
)
from verification.integration.auth_api_suite import run_auth_privacy_suite
from verification.integration.c1_commercial_driver import C1CommercialDriver
from verification.integration.commerce_market_suite import run_commerce_market_suite
from verification.integration.config import TargetConfig, load_target_config_from_env
from verification.integration.evidence import EXIT_BLOCKED, EXIT_FAIL, EXIT_PASS
from verification.integration.ops_security_load_suite import run_ops_security_load_suite
from verification.integration.pg_harness import Postgres16Harness
from verification.integration.wishu_provider_suite import run_wishu_provider_suite
from verification.mutation_suite import run_mutation_suite
from verification.responsive.e2e_driver import run_two_role_browser_suite
from verification.run_all import run_suite


def run_full_acceptance(
    config: TargetConfig | None = None,
    *,
    c1_repo_root: Path | None = None,
    manual_evidence: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run all standalone checks + external C1 probes; derive acceptance solely from execution evidence."""
    cfg = config or load_target_config_from_env()

    toolkit = run_suite(quiet=True)
    mutations = run_mutation_suite()
    disposition = load_and_validate_disposition()
    matrix = load_and_validate_obligations()

    tested_rev = cfg.expected_revision or toolkit["tested_revision"]

    pg_driver = C1CommercialDriver(config=cfg, pg=Postgres16Harness(cfg))
    ext_suites: dict[str, tuple[dict[str, Any], int]] = {
        "c1_concurrency_pg16": pg_driver.run_live_suite(),
        "c1_auth_privacy_api": run_auth_privacy_suite(cfg),
        "c1_commerce_and_market": run_commerce_market_suite(cfg),
        "c1_wishu_providers": run_wishu_provider_suite(cfg),
        "c1_browser_e2e": run_two_role_browser_suite(cfg),
        "c1_ops_security_load": run_ops_security_load_suite(cfg, repo_root=c1_repo_root),
    }

    ext_summaries = {name: s for name, (s, _) in ext_suites.items()}
    ext_codes = [ec for (_, ec) in ext_suites.values()]

    reconciled = reconcile_obligations_from_evidence(
        matrix,
        target_revision=tested_rev,
        toolkit_summary=toolkit,
        external_suites=ext_summaries,
        manual_evidence=manual_evidence,
    )

    standalone_ok = bool(toolkit.get("complete_toolkit_accepted")) and bool(mutations.get("passed"))
    any_ext_failed = any(ec == EXIT_FAIL for ec in ext_codes) or reconciled["c1_execution_counts"]["FAIL"] > 0
    all_ext_passed = all(ec == EXIT_PASS for ec in ext_codes)

    if not standalone_ok or any_ext_failed:
        full_c1_status = "FAIL"
        exit_code = EXIT_FAIL
    elif not all_ext_passed or reconciled["c1_execution_counts"]["PASS"] < reconciled["total_obligations"]:
        full_c1_status = "NOT_RUN"
        exit_code = EXIT_BLOCKED
    else:
        full_c1_status = "PASS"
        exit_code = EXIT_PASS

    mapped_or_manual = (
        matrix["implementation_counts"]["BUILT"]
        + matrix["implementation_counts"]["PARTIAL"]
    )
    return {
        "tested_revision": tested_rev,
        "c1_candidate_status": matrix["c1_candidate_status"],
        "derived_from_execution_evidence": reconciled["derived_from_execution_evidence"],
        "standalone_toolkit_status": "PASS" if standalone_ok else "FAIL",
        "standalone_module_tests_total": toolkit["total_tests"],
        "targeted_mutants_detected": f"{mutations['detected_mutants']}/{mutations['targeted_mutants']}",
        "disposition_confirmed_fixed": f"{disposition['summary']['CONFIRMED_FIXED']}/{disposition['total_review_items']}",
        "obligations_total": reconciled["total_obligations"],
        "obligations_asset_coverage_count": mapped_or_manual,
        "obligations_asset_coverage_pct": round((mapped_or_manual / reconciled["total_obligations"]) * 100.0, 2),
        "obligations_built_only_count": matrix["implementation_counts"]["BUILT"],
        "standalone_execution_counts": reconciled["standalone_execution_counts"],
        "c1_acceptance_passed_count": reconciled["c1_execution_counts"]["PASS"],
        "c1_execution_counts": reconciled["c1_execution_counts"],
        "c1_acceptance_pass_rate_pct": reconciled["c1_acceptance_pass_pct"],
        "full_c1_acceptance_status": full_c1_status,
        "exit_code": exit_code,
        "external_suites": ext_summaries,
        "reconciled_obligations": reconciled["obligations"],
        "note": "Obligation outcomes derived strictly from validated revision-bound execution evidence; never from static obligations.json.",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run MandiVoice full C1 acceptance verification (fail-closed).")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--c1-repo-root", type=Path, default=None, help="Optional isolated C1 checkout path.")
    args = parser.parse_args(argv)

    rep = run_full_acceptance(c1_repo_root=args.c1_repo_root)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(
            f"Standalone Toolkit: {rep['standalone_toolkit_status']} ({rep['standalone_module_tests_total']} module tests, "
            f"{rep['targeted_mutants_detected']} targeted mutants) | "
            f"Obligations Mapped/Built+Partial: {rep['obligations_asset_coverage_count']}/{rep['obligations_total']} ({rep['obligations_asset_coverage_pct']}%) | "
            f"C1 Acceptance Pass Rate (evidence-derived): {rep['c1_acceptance_passed_count']}/{rep['obligations_total']} ({rep['c1_acceptance_pass_rate_pct']}%) | "
            f"Full C1 Acceptance: {rep['full_c1_acceptance_status']} (exit={rep['exit_code']})"
        )
    return int(rep["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
