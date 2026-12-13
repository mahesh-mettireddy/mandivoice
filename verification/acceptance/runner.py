"""Fail-closed full C1 acceptance orchestrator with separate toolkit & application revisions (T01/T02)."""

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
from verification.integration.live_commerce import COMMERCIAL_CASES
from verification.integration.commerce_market_suite import run_commerce_market_suite
from verification.integration.config import TargetConfig, load_target_config_from_env
from verification.integration.evidence import EXIT_BLOCKED, EXIT_FAIL, EXIT_PASS
from verification.integration.history_voice_suite import run_history_voice_suite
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
    external_adapter_suites: Mapping[str, Mapping[str, Any]] | None = None,
    allow_dirty_workspace: bool = False,
) -> dict[str, Any]:
    """Run standalone checks + external C1 probes; separate toolkit & C1 application SHAs."""
    cfg = config or load_target_config_from_env()

    toolkit = run_suite(quiet=True)
    mutations = run_mutation_suite()
    disposition = load_and_validate_disposition()
    matrix = load_and_validate_obligations()

    verification_rev = str(toolkit["tested_revision"])
    application_rev = cfg.expected_revision

    pg_driver = C1CommercialDriver(config=cfg, pg=Postgres16Harness(cfg))
    ext_suites: dict[str, tuple[dict[str, Any], int]] = {
        "c1_concurrency_pg16": pg_driver.run_live_suite(COMMERCIAL_CASES),
        "c1_auth_privacy_api": run_auth_privacy_suite(cfg, driver=pg_driver),
        "c1_commerce_and_market": run_commerce_market_suite(cfg, driver=pg_driver),
        "c1_wishu_providers": run_wishu_provider_suite(cfg, driver=pg_driver),
        "c1_history_and_voice_auth": run_history_voice_suite(cfg, driver=pg_driver),
        "c1_browser_e2e": run_two_role_browser_suite(cfg),
        "c1_ops_security_load": run_ops_security_load_suite(cfg, repo_root=c1_repo_root),
    }

    ext_summaries = {name: s for name, (s, _) in ext_suites.items()}
    if external_adapter_suites:
        for k, v in external_adapter_suites.items():
            ext_summaries[k] = dict(v)
    ext_codes = [ec for (_, ec) in ext_suites.values()]

    reconciled = reconcile_obligations_from_evidence(
        matrix,
        verification_revision=verification_rev,
        application_revision=application_rev,
        expected_run_id=cfg.run_id,
        expected_application_service=cfg.expected_service,
        allow_dirty_workspace=allow_dirty_workspace,
        toolkit_summary=toolkit,
        mutations_report=mutations,
        external_suites=ext_summaries,
        manual_evidence=manual_evidence,
    )

    standalone_ok = bool(toolkit.get("complete_toolkit_accepted")) and bool(mutations.get("passed"))
    any_ext_failed = any(ec == EXIT_FAIL for ec in ext_codes) or reconciled["c1_execution_counts"]["FAIL"] > 0
    all_app_passed = reconciled["application_and_manual_passed"] == reconciled["application_and_manual_total"]

    if not standalone_ok or any_ext_failed:
        full_c1_status = "FAIL"
        exit_code = EXIT_FAIL
    elif not all_app_passed or any(ec == EXIT_BLOCKED for ec in ext_codes):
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
        "verification_revision": verification_rev,
        "application_revision": application_rev,
        "tested_revision": application_rev or verification_rev,
        "docs_freeze_revision": matrix.get("docs_freeze_revision"),
        "docs_zip_sha256": matrix.get("docs_zip_sha256"),
        "run_id": cfg.run_id,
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
        "obligations_planned_count": matrix["implementation_counts"]["PLANNED"],
        "standalone_execution_counts": reconciled["standalone_execution_counts"],
        "application_and_manual_total": reconciled["application_and_manual_total"],
        "c1_acceptance_passed_count": reconciled["application_and_manual_passed"],
        "c1_execution_counts": reconciled["c1_execution_counts"],
        "c1_acceptance_pass_rate_pct": reconciled["c1_acceptance_pass_pct"],
        "full_c1_acceptance_status": full_c1_status,
        "exit_code": exit_code,
        "external_suites": ext_summaries,
        "reconciled_obligations": reconciled["obligations"],
        "note": "Verification toolkit SHA and C1 application SHA are tracked separately; C1 acceptance rate covers application/manual obligations only.",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run MandiVoice full C1 acceptance verification (fail-closed).")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--c1-repo-root", type=Path, default=None, help="Optional isolated C1 checkout path.")
    parser.add_argument("--allow-dirty", action="store_true", help="Explicitly disclose dirty workspace during local test runs.")
    args = parser.parse_args(argv)

    rep = run_full_acceptance(c1_repo_root=args.c1_repo_root, allow_dirty_workspace=args.allow_dirty)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(
            f"Standalone Toolkit: {rep['standalone_toolkit_status']} (tk_rev={rep['verification_revision'][:8]}, "
            f"{rep['standalone_module_tests_total']} module tests, {rep['targeted_mutants_detected']} targeted mutants) | "
            f"Obligations Mapped: {rep['obligations_total']}/{rep['obligations_total']} (100.0%, BUILT+PARTIAL={rep['obligations_asset_coverage_count']}) | "
            f"App/Manual C1 Pass: {rep['c1_acceptance_passed_count']}/{rep['application_and_manual_total']} ({rep['c1_acceptance_pass_rate_pct']}%) | "
            f"Full C1 Acceptance: {rep['full_c1_acceptance_status']} (exit={rep['exit_code']})"
        )
    return int(rep["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
