"""Targeted deterministic adversarial mutation suite for the verification toolkit.

Constructs intentionally defective/forged candidate outputs and verifies that
each hardened verification boundary rejects them (no false-positive acceptance).

NOTE: This tests the verification toolkit boundaries against targeted synthetic
mutants; it is NOT comprehensive mutation testing of C1 production source code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable
from unittest.mock import patch

from verification.acceptance.matrix import (
    MatrixValidationError,
    load_and_validate_obligations,
    reconcile_obligations_from_evidence,
)
from verification.challenges.evaluator import evaluate_challenge_results
from verification.challenges.schema import load_and_validate_scenarios
from verification.integration.auth_api_suite import (
    AuthPrivacyContractViolation,
    C11_REQUIRED_ROUTE_PREFIXES,
    assert_c11_openapi_and_pagination,
    assert_cookie_origin_and_loopback_policy,
)
from verification.integration.c1_commercial_driver import (
    REQUIRED_C05_INDEX_TABLES,
    REQUIRED_C05_TABLES,
    REQUIRED_COLUMN_TYPES,
    REQUIRED_FOREIGN_KEYS,
    REQUIRED_UNIQUE_SCOPES,
    validate_c05_pg_catalog,
)
from verification.integration.comp_assertions import (
    CommercialInvariantViolation,
    assert_comp_13_r2_human_and_voice_authorization,
)
from verification.integration.commerce_market_suite import (
    CommerceContractViolation,
    assert_quotes_clone_and_demand_contracts,
)
from verification.integration.evidence import SuiteRunRecorder
from verification.integration.history_voice_suite import (
    HistoryVoiceContractViolation,
    assert_h02_history_and_evidence_isolation,
    assert_h03_bounded_context_and_preference_safety,
    assert_v03_challenge_binding_and_replay_guards,
    assert_v04_evidence_bytea_and_mediarecorder_bounds,
    assert_v07_browser_audio_hardware_lifecycle,
)
from verification.integration.ops_security_load_suite import (
    OpsContractViolation,
    assert_p01_google_only_dependencies,
)
from verification.integration.wishu_provider_suite import (
    WishuProviderContractViolation,
    validate_model_interpretation_contract,
)
from verification.market.validator import evaluate_comparable_evidence
from verification.oracle.comparator import (
    ProductionAllocationResult,
    compare_allocation_result,
)
from verification.oracle.models import BudgetMode, ExecutableLot, SplitMode
from verification.reporting.aggregator import build_acceptance_report
from verification.reporting.ingest import EvidenceValidationError, parse_junit_xml
from verification.responsive.e2e_driver import (
    TwoRoleE2EViolation,
    assert_u03_orders_committed_receipts_only,
)
from verification.responsive.smoke_runner import run_readonly_smoke
from verification.responsive.validator import (
    ResponsiveValidationError,
    evaluate_browser_results,
    validate_evidence_inventory,
)
from verification.run_all import run_suite
from verification.voice.evaluator import ExtractionOutput, evaluate_case, verify_source_quote_r2
from verification.voice.schema import load_and_validate_corpus


@dataclass(frozen=True)
class MutantCheck:
    mutant_id: str
    issue_ref: str
    module: str
    description: str
    check_fn: Callable[[], tuple[bool, str]]


def _golden_fixture_a_lots() -> list[ExecutableLot]:
    return [
        ExecutableLot(lot_id="LOT_A", supplier_id="SUP_A", stock_kg=300, rate_paise_per_kg=2500, version=1),
        ExecutableLot(lot_id="LOT_B", supplier_id="SUP_B", stock_kg=200, rate_paise_per_kg=2600, version=1),
        ExecutableLot(lot_id="LOT_C", supplier_id="SUP_C", stock_kg=200, rate_paise_per_kg=2700, version=1),
    ]


def _mut_or_01_wrong_executable() -> tuple[bool, str]:
    lots = _golden_fixture_a_lots()
    cand = ProductionAllocationResult(
        case_id="MUT_OR_01",
        executable=False,
        status="FULL",
        allocated_kg=500,
        total_cost_paise=1_270_000,
        allocations={"LOT_A": 300, "LOT_B": 200},
    )
    out = compare_allocation_result(lots, 500, BudgetMode.CAPPED, 1_300_000, SplitMode.MULTI_LOT, cand)
    detected = (not out.passed) and (out.verdict == "EXECUTABLE_MISMATCH")
    return detected, f"passed={out.passed}, verdict={out.verdict}"


def _mut_or_02_forbidden_auth_status() -> tuple[bool, str]:
    lots = _golden_fixture_a_lots()
    cand = ProductionAllocationResult(
        case_id="MUT_OR_02",
        executable=True,
        status="COMMITTED",
        allocated_kg=500,
        total_cost_paise=1_270_000,
        allocations={"LOT_A": 300, "LOT_B": 200},
    )
    out = compare_allocation_result(lots, 500, BudgetMode.CAPPED, 1_300_000, SplitMode.MULTI_LOT, cand)
    detected = (not out.passed) and (out.verdict in ("CONSTRAINT_VIOLATION", "STATUS_MISMATCH"))
    return detected, f"passed={out.passed}, verdict={out.verdict}"


def _mut_vo_01_missing_source_quotes() -> tuple[bool, str]:
    corpus = load_and_validate_corpus()
    fx = next(f for f in corpus if f.source_quotes and f.expected_field_values)
    output = ExtractionOutput(
        fixture_id=fx.fixture_id,
        intent=fx.expected_intent,
        extracted_fields=dict(fx.expected_field_values),
        numeric_roles=dict(fx.expected_numeric_roles),
        patches=(),
        applied_to_generation=fx.prior_context.get("active_generation"),
    )
    res = evaluate_case(fx, output)
    detected = not res.passed
    return detected, f"passed={res.passed}, reasons={res.errors}"


def _mut_vo_04_wrong_numeric_role() -> tuple[bool, str]:
    corpus = load_and_validate_corpus()
    fx = next(
        f for f in corpus
        if f.expected_numeric_roles and "qty_kg" in f.expected_numeric_roles
        and any(k in f.expected_numeric_roles for k in ("rate_paise_per_kg", "budget_paise"))
    )
    bad_roles = dict(fx.expected_numeric_roles)
    other_key = next(k for k in ("rate_paise_per_kg", "budget_paise") if k in bad_roles)
    bad_roles["qty_kg"], bad_roles[other_key] = bad_roles[other_key], bad_roles["qty_kg"]
    if bad_roles["qty_kg"] == bad_roles[other_key]:
        bad_roles[other_key] = int(bad_roles[other_key]) + 999
    patches = tuple(
        {"field": sq.field, "op": sq.op, "proposed_value": sq.expected_value, "source_quote": sq.source_quote, **({"occurrence": sq.occurrence} if sq.occurrence is not None else {})}
        for sq in fx.source_quotes
    )
    output = ExtractionOutput(
        fixture_id=fx.fixture_id,
        intent=fx.expected_intent,
        extracted_fields=dict(fx.expected_field_values),
        numeric_roles=bad_roles,
        patches=patches,
        applied_to_generation=fx.prior_context.get("active_generation"),
    )
    res = evaluate_case(fx, output)
    detected = not res.passed
    return detected, f"passed={res.passed}, reasons={res.errors}"


def _mut_vo_05_contradictory_patches() -> tuple[bool, str]:
    corpus = load_and_validate_corpus()
    fx = next(f for f in corpus if f.source_quotes)
    sq0 = fx.source_quotes[0]
    patches = tuple(
        {"field": sq.field, "op": sq.op, "proposed_value": sq.expected_value, "source_quote": sq.source_quote, **({"occurrence": sq.occurrence} if sq.occurrence is not None else {})}
        for sq in fx.source_quotes
    ) + (
        {"field": sq0.field, "op": sq0.op, "proposed_value": 999999, "source_quote": sq0.source_quote},
    )
    output = ExtractionOutput(
        fixture_id=fx.fixture_id,
        intent=fx.expected_intent,
        extracted_fields=dict(fx.expected_field_values),
        numeric_roles=dict(fx.expected_numeric_roles),
        patches=patches,
        applied_to_generation=fx.prior_context.get("active_generation"),
    )
    res = evaluate_case(fx, output)
    detected = not res.passed
    return detected, f"passed={res.passed}, reasons={res.errors}"


def _mut_ch_01_forged_evidence() -> tuple[bool, str]:
    scenarios = load_and_validate_scenarios()
    scen = scenarios[0]
    payload = {
        "results": [
            {
                "scenario_id": scen.scenario_id,
                "status": "PASS",
                "evidence": {"arbitrary_note": "claimed passed without required fields"},
            }
        ]
    }
    out = evaluate_challenge_results(scenarios, payload)
    r0 = out["results"][0]
    detected = (
        out["passed_count"] == 0
        and out["failed_count"] == 1
        and (not out["suite_accepted"])
        and r0["validated_status"] == "FAIL"
        and bool(r0["errors"])
    )
    return detected, f"validated_status={r0['validated_status']}, suite_accepted={out['suite_accepted']}, errors={r0['errors']}"


def _mut_ch_02_incomplete_coverage() -> tuple[bool, str]:
    scenarios = load_and_validate_scenarios()
    scen01 = scenarios[0]
    req_ev: dict[str, Any] = {}
    for fname, spec in scen01.evidence_schema.get("required_fields", {}).items():
        if "equals" in spec:
            req_ev[fname] = spec["equals"]
        elif spec.get("type") == "bool":
            req_ev[fname] = True
        elif spec.get("type") == "int":
            req_ev[fname] = max(int(spec.get("min", 0)), 1)
        else:
            req_ev[fname] = "VERIFIED_VALUE"
    payload = {
        "results": [
            {
                "scenario_id": scen01.scenario_id,
                "status": "PASS",
                "evidence": req_ev,
            }
        ]
    }
    out = evaluate_challenge_results(scenarios, payload)
    detected = (not out["suite_accepted"]) and out["partial_coverage"] and (out["not_run_count"] == len(scenarios) - 1)
    return detected, f"suite_accepted={out['suite_accepted']}, partial={out['partial_coverage']}, not_run={out['not_run_count']}"


def _mut_mk_01_incompatible_variety_merge() -> tuple[bool, str]:
    rows = [
        {"commodity": "Paddy", "variety": "Sona Masoori", "grade": "FAQ", "market": "Nandyal", "district": "Nandyal", "state": "AP", "date": "2026-12-10", "min_price": 2400, "modal_price": 2500, "max_price": 2600, "unit": "INR_PER_QUINTAL", "source": "AGMARKNET"},
        {"commodity": "Paddy", "variety": "BPT-5204", "grade": "FAQ", "market": "Nandyal", "district": "Nandyal", "state": "AP", "date": "2026-12-10", "min_price": 2800, "modal_price": 2900, "max_price": 3000, "unit": "INR_PER_QUINTAL", "source": "AGMARKNET"},
    ]
    res = evaluate_comparable_evidence(rows, commodity="Paddy", reference_date=date(2026, 12, 12), market="Nandyal", district="Nandyal", state="AP")
    detected = (res["availability"] == "NEEDS_VARIETY_OR_GRADE_SELECTION") and (len(res["compatibility_groups"]) == 2)
    return detected, f"availability={res['availability']}, groups={len(res.get('compatibility_groups', []))}"


def _mut_mk_02_duplicate_biased_median() -> tuple[bool, str]:
    rows = [
        {"commodity": "Paddy", "variety": "Sona", "grade": "FAQ", "market": "Guntur", "district": "Guntur", "state": "AP", "date": "2026-11-25", "min_price": 2900, "modal_price": 3000, "max_price": 3100, "unit": "INR_PER_QUINTAL", "source": "AGMARKNET"},
        {"commodity": "Paddy", "variety": "Sona", "grade": "FAQ", "market": "Guntur", "district": "Guntur", "state": "AP", "date": "2026-11-25", "min_price": 2900, "modal_price": 3000, "max_price": 3100, "unit": "INR_PER_QUINTAL", "source": "AGMARKNET"},
        {"commodity": "Paddy", "variety": "Sona", "grade": "FAQ", "market": "Guntur", "district": "Guntur", "state": "AP", "date": "2026-11-25", "min_price": 2900, "modal_price": 3000, "max_price": 3100, "unit": "INR_PER_QUINTAL", "source": "AGMARKNET"},
        {"commodity": "Paddy", "variety": "Sona", "grade": "FAQ", "market": "Kurnool", "district": "Kurnool", "state": "AP", "date": "2026-11-26", "min_price": 1900, "modal_price": 2000, "max_price": 2100, "unit": "INR_PER_QUINTAL", "source": "AGMARKNET"},
    ]
    res = evaluate_comparable_evidence(rows, commodity="Paddy", variety="Sona", grade="FAQ", reference_date=date(2026, 12, 12), state="AP")
    detected = res["availability"] == "UNAVAILABLE"
    return detected, f"availability={res['availability']}, reason={res.get('reason')}"


def _mut_ev_02_all_skipped_junit() -> tuple[bool, str]:
    xml = '<testsuite name="pg_integration" tests="3" failures="0" errors="0" skipped="3"><testcase name="t1"><skipped/></testcase><testcase name="t2"><skipped/></testcase><testcase name="t3"><skipped/></testcase></testsuite>'
    parsed = parse_junit_xml(xml)
    detected = (parsed["status"] == "NOT_RUN") and (parsed["all_skipped"] is True)
    return detected, f"status={parsed['status']}, all_skipped={parsed['all_skipped']}"


def _mut_ev_03_concealed_junit_failure() -> tuple[bool, str]:
    xml = '<testsuite name="pg_integration" tests="2" failures="0" errors="0" skipped="0"><testcase name="t1"/><testcase name="t2"><failure message="db error">boom</failure></testcase></testsuite>'
    try:
        parse_junit_xml(xml)
        return False, "Unexpectedly accepted JUnit with concealed <failure> element"
    except EvidenceValidationError as exc:
        return True, f"Rejected with EvidenceValidationError: {exc}"


def _mut_ev_01_one_of_six_acceptance() -> tuple[bool, str]:
    report = build_acceptance_report(
        revision="testrev",
        branch="test/verification-toolkit",
        environment={"python": "3.11", "platform": "win32"},
        commands=[],
        module_statuses={"oracle": {"implementation_status": "BUILT", "standalone_test_status": "PASS"}},
        toolkit_summary={
            "source_type": "toolkit_summary",
            "results": [{"module": "oracle", "execution_status": "PASS", "exit_code": 0}],
        },
    )
    detected = (
        report["complete_toolkit_acceptance"] == "INCOMPLETE"
        and report["declared_scope_toolkit_status"] == "PASS"
        and report["overall_c1_application_acceptance"] == "NOT_RUN"
    )
    return detected, f"complete={report['complete_toolkit_acceptance']}, scope={report['declared_scope_toolkit_status']}, c1={report['overall_c1_application_acceptance']}"


def _mut_ui_03_missing_touch_measurement() -> tuple[bool, str]:
    payload = {
        "browser_executed": True,
        "results": [
            {
                "check_id": "UI_14_TOUCH_TARGETS",
                "viewport_id": "mobile_small",
                "status": "PASS",
            }
        ],
    }
    res = evaluate_browser_results(payload, verify_files_exist=False)
    detected = (res["failed_checks"] == 1) and (res["passed_checks"] == 0) and (not res["full_ui_accepted"])
    return detected, f"failed={res['failed_checks']}, passed={res['passed_checks']}, accepted={res['full_ui_accepted']}"


def _mut_ui_04_escaping_evidence_path() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        res = validate_evidence_inventory(
            [{"check_id": "UI_01_FARMER_HOME", "viewport_id": "mobile_small", "path": "../../etc/passwd", "sha256": "0" * 64}],
            base_dir=root,
            verify_files_exist=False,
        )
        detected = not res["valid"]
        return detected, f"valid={res['valid']}, errors={res['errors']}"


def _mut_ui_07_http_500_smoke() -> tuple[bool, str]:
    class _FakeResponse:
        status = 500

    class _FakePage:
        def set_viewport_size(self, _):
            pass

        def goto(self, *args, **kwargs):
            return _FakeResponse()

        def title(self):
            return "Internal Server Error"

        def inner_text(self, _):
            return "500 Server Error"

        def evaluate(self, _):
            return {"scrollWidth": 360, "innerWidth": 360, "h1Text": ""}

        def close(self):
            pass

    class _FakeBrowser:
        def new_page(self, **kwargs):
            return _FakePage()

        def close(self):
            pass

    class _FakePW:
        class chromium:
            @staticmethod
            def launch(headless=True):
                return _FakeBrowser()

    class _FakeCM:
        def __enter__(self):
            return _FakePW()

        def __exit__(self, *args):
            return False

    fake_sync_api = type("FakeSyncApi", (), {"sync_playwright": staticmethod(lambda: _FakeCM())})
    with patch.dict(sys.modules, {"playwright": type("P", (), {}), "playwright.sync_api": fake_sync_api}):
        out = run_readonly_smoke("http://127.0.0.1:9999")
    detected = out.get("status") == "INVALID_HTTP_RESPONSE"
    return detected, f"status={out.get('status')}"


def _mut_run_01_missing_module() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        fake_mod = root / "verification" / "missing_mod"
        fake_mod.mkdir(parents=True)
        modules_map = {
            "oracle": {"name": "Fake Missing", "dir": "verification/missing_mod", "gate": "G05"},
        }
        status_path = root / "MODULE_STATUS.json"
        status_path.write_text(
            json.dumps({"modules": {"oracle": {"implementation_status": "VERIFIED"}}}),
            encoding="utf-8",
        )
        summary = run_suite(repo_root=root, status_file=status_path, modules_map=modules_map)
        detected = (
            summary["exit_code"] == 1
            and not summary["complete_toolkit_accepted"]
            and summary["stale_status_detected"]
        )
        return detected, f"exit_code={summary['exit_code']}, accepted={summary['complete_toolkit_accepted']}, stale={summary['stale_status_detected']}"


def _mut_t03_pagination_missing_items() -> tuple[bool, str]:
    openapi = {"paths": {p: {} for p in C11_REQUIRED_ROUTE_PREFIXES}}
    try:
        assert_c11_openapi_and_pagination(
            openapi,
            200,
            None,
            pagination_probe_path="/api/v1/listings?limit=500",
            response_json={"wrong": "shape"},
        )
        return False, "accepted malformed pagination payload without items"
    except AuthPrivacyContractViolation as exc:
        detected = "items" in str(exc) or "pagination" in str(exc).lower()
        return detected, f"rejected={exc}"


def _mut_t04_unknown_selected_quote() -> tuple[bool, str]:
    try:
        assert_quotes_clone_and_demand_contracts(
            quote_plan_response={"executable": False, "selected_quote_ids": ["q1", "q_unknown"]},
            confirmed_quote_ids=["q1"],
            unconfirmed_quote_ids=["q2"],
            cloned_goal_payload={"cloned_from_id": "g0", "offers_count": 0, "agreements_count": 0, "approvals_count": 0},
            original_goal_id="g0",
            public_demand_payload={"commodity": "tomato", "qty_kg": 300},
            private_canary="13987654",
            farmer_opportunities_payload=[{"demand_id": "d1", "qty_kg": 300}],
        )
        return False, "accepted unknown selected quote ID q_unknown"
    except CommerceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t05_incomplete_wishu_interpretation() -> tuple[bool, str]:
    try:
        validate_model_interpretation_contract({"intent": "CREATE_DRAFT", "target": {"kind": "SELLER_DRAFT"}, "patches": []})
        return False, "accepted CREATE_DRAFT with empty patches"
    except WishuProviderContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t08_missing_partial_consent_predicate() -> tuple[bool, str]:
    cols = {
        tbl: {c: {"data_type": ts[0], "udt_name": ts[0], "nullable": False} for c, ts in cmap.items()}
        for tbl, cmap in REQUIRED_COLUMN_TYPES.items()
    }
    indexes: dict[str, list[dict[str, Any]]] = {}
    for tbl, ucols in REQUIRED_UNIQUE_SCOPES:
        indexes.setdefault(tbl, []).append({"unique": True, "primary": False, "columns": list(ucols), "predicate": None})
    # Missing WHERE state='VALID' AND bound_offer_id IS NOT NULL predicate!
    indexes.setdefault("partial_consents", []).append(
        {"unique": True, "primary": False, "columns": ["bound_offer_id", "bound_terms_version"], "predicate": None}
    )
    for tbl in REQUIRED_C05_INDEX_TABLES:
        indexes.setdefault(tbl, []).append({"unique": False, "primary": False, "columns": ["id"], "predicate": None})
    cat = {
        "tables": list(REQUIRED_C05_TABLES) + ["alembic_version"],
        "columns": cols,
        "checks": {
            "listings": ["CHECK ((remaining_qty_kg >= 0) AND (remaining_qty_kg <= initial_qty_kg))", "CHECK ((ask_rate_paise_per_kg > 0))"],
            "buyer_goals": ["CHECK (((budget_mode = 'CAPPED') AND (budget_paise >= 0)) OR (budget_mode IN ('UNKNOWN','UNLIMITED')))"],
            "offer_terms": ["CHECK ((qty_kg > 0) AND (rate_paise_per_kg > 0) AND (total_paise = qty_kg * rate_paise_per_kg))"],
            "agreements": ["CHECK ((qty_kg > 0) AND (rate_paise_per_kg > 0) AND (total_paise = qty_kg * rate_paise_per_kg))"],
            "partial_consents": ["CHECK (state IN ('VALID', 'INVALIDATED'))"],
        },
        "indexes": indexes,
        "foreign_keys": [{"table": t, "ref_table": r, "delete_rule": "RESTRICT"} for t, r in REQUIRED_FOREIGN_KEYS],
        "cascade_fks": [],
        "alembic_revisions": ["0001_head"],
    }
    res = validate_c05_pg_catalog(cat)
    return (not res["valid"]), f"valid={res['valid']}, errors={res['errors']}"


def _mut_t09_prose_only_evidence() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as td:
        rec = SuiteRunRecorder("mut_t09", "HARNESS", "run_mut", expected_case_ids=("C1",), runs_dir=Path(td))
        try:
            rec.record_case("C1", "PASS", assertions=("check succeeded",))
            return False, "accepted prose-only PASS without structured observed_assertions"
        except ValueError as exc:
            return True, f"rejected={exc}"


def _valid_v04_evidence(raw: bytes) -> dict[str, Any]:
    return {
        "recording_consent_explicit": True,
        "duration_s": 4.0,
        "mime_type": "audio/webm",
        "audio_sha256": hashlib.sha256(raw).hexdigest(),
        "original_provider_transcript": "Yes approve",
        "corrected_transcript": None,
        "original_bytes_mutated": False,
        "proposal_id": "prop_1",
        "terms_version": 1,
        "terms_hash": "h1",
        "actor_id": "u1",
        "session_ref": "sess_1",
        "challenge_id": "ch_1",
        "prompt_snapshot": "Approve?",
        "outcome": "COMMITTED",
        "terminal_metadata_immutable": True,
    }


def _mut_t18_01_unauth_history_access() -> tuple[bool, str]:
    try:
        assert_h02_history_and_evidence_isolation(
            cross_account_history_status=200,
            cross_account_search_status=404,
            cross_account_cursor_status=404,
            cross_account_evidence_status=404,
            customer_admin_status=403,
            private_buyer_canary="13999111",
            operational_logs=[],
            admin_stats_payload={},
            bilateral_offer_payload={},
        )
        return False, "accepted cross-account HTTP 200 history read"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_02_stale_challenge_confirmation() -> tuple[bool, str]:
    try:
        assert_v03_challenge_binding_and_replay_guards(
            challenge_ttl_s=95.0,
            proposal_remaining_ttl_s=120.0,
            reused_challenge_status=409,
            prerecorded_replay_status=409,
            changed_terms_status=409,
            revoked_session_status=401,
            simultaneous_manual_voice_winners=1,
            unknown_reconciliation_outcome="UNKNOWN",
            reconciled_with_same_action_key=True,
        )
        return False, "accepted >90s challenge TTL"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_03_missing_recording_consent() -> tuple[bool, str]:
    raw = b"PCM_BYTES"
    ev = dict(_valid_v04_evidence(raw), recording_consent_explicit=False)
    try:
        assert_v04_evidence_bytea_and_mediarecorder_bounds(
            ev,
            original_audio_bytes=raw,
            cross_account_get_status=404,
            recorder_negotiated_mime="audio/webm",
            supported_recorder_mimes=["audio/webm"],
            over_limit_confirmation_status=413,
            truncated_or_bad_mime_status=422,
        )
        return False, "accepted voice evidence without explicit recording consent"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_04_audio_hash_mismatch() -> tuple[bool, str]:
    raw = b"PCM_BYTES"
    ev = dict(_valid_v04_evidence(raw), audio_sha256="f" * 64)
    try:
        assert_v04_evidence_bytea_and_mediarecorder_bounds(
            ev,
            original_audio_bytes=raw,
            cross_account_get_status=404,
            recorder_negotiated_mime="audio/webm",
            supported_recorder_mimes=["audio/webm"],
            over_limit_confirmation_status=413,
            truncated_or_bad_mime_status=422,
        )
        return False, "accepted mismatched BYTEA SHA-256 digest"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_05_missing_proposal_binding() -> tuple[bool, str]:
    raw = b"PCM_BYTES"
    ev = dict(_valid_v04_evidence(raw), proposal_id="")
    try:
        assert_v04_evidence_bytea_and_mediarecorder_bounds(
            ev,
            original_audio_bytes=raw,
            cross_account_get_status=404,
            recorder_negotiated_mime="audio/webm",
            supported_recorder_mimes=["audio/webm"],
            over_limit_confirmation_status=413,
            truncated_or_bad_mime_status=422,
        )
        return False, "accepted voice evidence without proposal_id binding"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_06_stripped_negation_quote() -> tuple[bool, str]:
    res = verify_source_quote_r2("300 kg tomato, do not approve 25", "approve 25")
    return (not res.ok), f"ok={res.ok}, reason={res.reason}"


def _mut_t18_07_duplicate_manual_voice_winner() -> tuple[bool, str]:
    try:
        assert_v03_challenge_binding_and_replay_guards(
            challenge_ttl_s=60.0,
            proposal_remaining_ttl_s=90.0,
            reused_challenge_status=409,
            prerecorded_replay_status=409,
            changed_terms_status=409,
            revoked_session_status=401,
            simultaneous_manual_voice_winners=2,
            unknown_reconciliation_outcome="UNKNOWN",
            reconciled_with_same_action_key=True,
        )
        return False, "accepted 2 winners on simultaneous manual+voice race"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_08_combined_submit_and_model_approve() -> tuple[bool, str]:
    valid_ok = {
        "authenticated": True,
        "csrf_valid": True,
        "session_valid": True,
        "terms_version_matched": True,
        "expected_hash_matched": True,
        "not_expired": True,
        "consent_satisfied": True,
        "status": 200,
    }
    valid_voice = {
        **valid_ok,
        "recording_consent_explicit": True,
        "active_challenge_valid": True,
        "evidence_persisted": True,
        "explicit_unambiguous_intent": True,
        "status": 200,
    }
    try:
        assert_comp_13_r2_human_and_voice_authorization(
            manual_human_decision=valid_ok,
            voice_human_decision=valid_voice,
            model_decision_statuses=[200],
            ordinary_chat_assent_statuses=[409],
            combined_submit_and_approve_status=200,
            combined_consent_and_agreement_status=422,
            offer_submit_created_approval=False,
            counteroffer_submit_created_approval=False,
            counteroffer_invalidated_prior_approvals=True,
            counteroffer_invalidated_prior_consent=True,
            shared_dialog_combined_backend_decisions=False,
            unauthorized_consequential_deltas=0,
        )
        return False, "accepted model approval and combined submit+approve"
    except CommercialInvariantViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_09_stale_history_as_live_authority() -> tuple[bool, str]:
    try:
        assert_h03_bounded_context_and_preference_safety(
            context_recent_turns_count=2,
            context_token_count=400,
            max_context_tokens=2048,
            injected_preferences=[],
            stale_history_authorized_commercial_action=True,
            resume_revalidated_live_versions=True,
        )
        return False, "accepted stale history acting as live commercial authority"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_10_unsupported_provider_active() -> tuple[bool, str]:
    try:
        assert_p01_google_only_dependencies(["fastapi", "boto3"], ["APP_ENV"], ["BedrockLLMAdapter"])
        return False, "accepted non-Google Bedrock dependency/adapter"
    except OpsContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_11_overlapping_tts_and_mic() -> tuple[bool, str]:
    try:
        assert_v07_browser_audio_hardware_lifecycle(
            mic_denied_manual_usable=True,
            tts_stopped_before_capture=False,
            overlapping_tts_and_mic=True,
            background_mic_active=False,
            tracks_stopped_on_account_switch=True,
            tts_failure_canonical_text_visible=True,
            simulated_waveform_used=False,
        )
        return False, "accepted overlapping TTS and mic confirmation capture"
    except HistoryVoiceContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_12_insecure_non_loopback_cookie() -> tuple[bool, str]:
    try:
        assert_cookie_origin_and_loopback_policy(
            cookie_header_str="mv_session=x; HttpOnly; SameSite=Lax",
            app_env="local",
            local_loopback_http=True,
            bind_host="0.0.0.0",
            request_host="192.168.1.50",
            localhost_vs_127_mismatch_status=403,
            hostile_origin_status=403,
            lan_http_insecure_cookie_startup_rejected=True,
        )
        return False, "accepted insecure non-Secure cookie on non-loopback LAN IP"
    except AuthPrivacyContractViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_13_pending_offer_in_orders() -> tuple[bool, str]:
    shared = {"agreement_id": "ag1", "qty_kg": 300, "rate_paise_per_kg": 2500, "total_paise": 750_000, "terms_hash": "h1"}
    try:
        assert_u03_orders_committed_receipts_only(
            orders_items=[{"offer_id": "o1", "state": "OPEN"}],
            buyer_receipt=shared,
            seller_receipt=shared,
            buyer_private_progress_exposed_to_seller=False,
        )
        return False, "accepted OPEN pending offer in Orders"
    except TwoRoleE2EViolation as exc:
        return True, f"rejected={exc}"


def _mut_t18_14_stale_acceptance_evidence() -> tuple[bool, str]:
    mat = load_and_validate_obligations(verify_test_refs=False)
    tk = {
        "tested_revision": "tk_new",
        "workspace_dirty": False,
        "results": [{"module": m, "execution_status": "PASS", "tests_run": 1, "failures": 0, "errors": 0, "skipped": 0} for m in ("oracle", "voice", "challenges", "market", "reporting", "responsive")],
    }
    try:
        reconcile_obligations_from_evidence(
            mat,
            verification_revision="tk_new",
            application_revision="app_new",
            toolkit_summary=tk,
            external_suites={"s1": {"run_id": "r1", "application_revision": "app_old", "application_service": "mandivoice", "cases": [{"case_id": "H01", "status": "PASS", "observed_assertions": [{"assertion_id": "a", "expected": 1, "observed": 1, "passed": True}]}]}},
        )
        return False, "accepted stale application revision evidence"
    except MatrixValidationError as exc:
        return True, f"rejected={exc}"


MUTANTS: tuple[MutantCheck, ...] = (
    MutantCheck("MUT_OR_01", "OR-01", "oracle", "Correct arithmetic with executable=False rejected", _mut_or_01_wrong_executable),
    MutantCheck("MUT_OR_02", "OR-02", "oracle", "Forbidden COMMITTED authorization status rejected", _mut_or_02_forbidden_auth_status),
    MutantCheck("MUT_VO_01", "VO-01", "voice", "Missing required source_quotes rejected even when patches empty", _mut_vo_01_missing_source_quotes),
    MutantCheck("MUT_VO_04", "VO-04", "voice", "Swapped quantity/price numeric roles rejected", _mut_vo_04_wrong_numeric_role),
    MutantCheck("MUT_VO_05", "VO-05", "voice", "Contradictory duplicate patches on same field rejected", _mut_vo_05_contradictory_patches),
    MutantCheck("MUT_CH_01", "CH-01", "challenges", "Arbitrary non-empty challenge evidence rejected", _mut_ch_01_forged_evidence),
    MutantCheck("MUT_CH_02", "CH-02", "challenges", "Single passing scenario does not pass full challenge suite", _mut_ch_02_incomplete_coverage),
    MutantCheck("MUT_MK_01", "MK-01", "market", "Incompatible varieties are never silently merged", _mut_mk_01_incompatible_variety_merge),
    MutantCheck("MUT_MK_02", "MK-02", "market", "Duplicate observations cannot fake 3 distinct market/date keys", _mut_mk_02_duplicate_biased_median),
    MutantCheck("MUT_EV_02", "EV-02", "reporting", "All-skipped JUnit XML never marked PASS", _mut_ev_02_all_skipped_junit),
    MutantCheck("MUT_EV_03", "EV-03", "reporting", "Concealed JUnit <failure> rejected against declared counts", _mut_ev_03_concealed_junit_failure),
    MutantCheck("MUT_EV_01", "EV-01", "reporting", "1-of-6 passing modules cannot mark complete toolkit PASS", _mut_ev_01_one_of_six_acceptance),
    MutantCheck("MUT_UI_03", "UI-03", "responsive", "Touch-target check without measurements rejected", _mut_ui_03_missing_touch_measurement),
    MutantCheck("MUT_UI_04", "UI-04", "responsive", "Parent-directory traversal in evidence inventory rejected", _mut_ui_04_escaping_evidence_path),
    MutantCheck("MUT_UI_07", "UI-07", "responsive", "HTTP 500 response classified INVALID_HTTP_RESPONSE", _mut_ui_07_http_500_smoke),
    MutantCheck("MUT_RUN_01", "RUN-01", "runner", "Missing module tests fail closed and flag stale MODULE_STATUS", _mut_run_01_missing_module),
    MutantCheck("MUT_T03_01", "T03", "integration", "Malformed pagination payload without items rejected", _mut_t03_pagination_missing_items),
    MutantCheck("MUT_T04_01", "T04", "integration", "Unknown selected quote ID rejected even when confirmed list non-empty", _mut_t04_unknown_selected_quote),
    MutantCheck("MUT_T05_01", "T05", "integration", "CREATE_DRAFT without patches rejected by C09 union validator", _mut_t05_incomplete_wishu_interpretation),
    MutantCheck("MUT_T08_01", "T08", "integration", "partial_consents unique index missing partial WHERE predicate rejected", _mut_t08_missing_partial_consent_predicate),
    MutantCheck("MUT_T09_01", "T09", "evidence", "Prose-only PASS without observed_assertions rejected", _mut_t09_prose_only_evidence),
    MutantCheck("MUT_T18_01", "T18/H02", "integration", "Unauthorized cross-account history HTTP 200 rejected", _mut_t18_01_unauth_history_access),
    MutantCheck("MUT_T18_02", "T18/V03", "integration", "Stale >90s voice confirmation challenge TTL rejected", _mut_t18_02_stale_challenge_confirmation),
    MutantCheck("MUT_T18_03", "T18/V04", "integration", "Voice evidence without explicit recording consent rejected", _mut_t18_03_missing_recording_consent),
    MutantCheck("MUT_T18_04", "T18/V04", "integration", "Voice evidence audio SHA-256 hash mismatch rejected", _mut_t18_04_audio_hash_mismatch),
    MutantCheck("MUT_T18_05", "T18/V04", "integration", "Voice evidence missing proposal_id binding rejected", _mut_t18_05_missing_proposal_binding),
    MutantCheck("MUT_T18_06", "T18/G02", "voice", "Source quote stripping negation prefix rejected", _mut_t18_06_stripped_negation_quote),
    MutantCheck("MUT_T18_07", "T18/V03", "integration", "Duplicate manual+voice simultaneous race winners rejected", _mut_t18_07_duplicate_manual_voice_winner),
    MutantCheck("MUT_T18_08", "T18/COMP-13", "integration", "Model approval & combined submit+approve shortcut rejected", _mut_t18_08_combined_submit_and_model_approve),
    MutantCheck("MUT_T18_09", "T18/H03", "integration", "Stale history treated as live commercial authority rejected", _mut_t18_09_stale_history_as_live_authority),
    MutantCheck("MUT_T18_10", "T18/P01", "integration", "Non-Google Bedrock dependency/adapter rejected", _mut_t18_10_unsupported_provider_active),
    MutantCheck("MUT_T18_11", "T18/V07", "integration", "Overlapping TTS and confirmation mic capture rejected", _mut_t18_11_overlapping_tts_and_mic),
    MutantCheck("MUT_T18_12", "T18/AUTH-02", "integration", "Insecure non-Secure cookie on non-loopback LAN rejected", _mut_t18_12_insecure_non_loopback_cookie),
    MutantCheck("MUT_T18_13", "T18/U03", "responsive", "Pending OPEN offer displayed in Orders rejected", _mut_t18_13_pending_offer_in_orders),
    MutantCheck("MUT_T18_14", "T18/EV", "acceptance", "Stale application revision in external evidence rejected", _mut_t18_14_stale_acceptance_evidence),
)


def run_mutation_suite() -> dict[str, Any]:
    """Execute every targeted mutant check and report detection counts."""
    results: list[dict[str, Any]] = []
    detected = 0
    surviving: list[str] = []

    for m in MUTANTS:
        ok, detail = m.check_fn()
        if ok:
            detected += 1
        else:
            surviving.append(m.mutant_id)
        results.append(
            {
                "mutant_id": m.mutant_id,
                "issue_ref": m.issue_ref,
                "module": m.module,
                "description": m.description,
                "detected": ok,
                "detail": detail,
            }
        )

    total = len(MUTANTS)
    return {
        "scope_note": "Targeted adversarial mutants against verification boundaries (not production code mutation coverage).",
        "targeted_mutants": total,
        "detected_mutants": detected,
        "surviving_mutants": len(surviving),
        "surviving_ids": surviving,
        "passed": len(surviving) == 0 and total > 0,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run targeted adversarial verification mutation suite.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    report = run_mutation_suite()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Targeted Mutants: {report['detected_mutants']}/{report['targeted_mutants']} detected "
            f"(surviving={report['surviving_mutants']})"
        )
        for item in report["results"]:
            tag = "DETECTED" if item["detected"] else "SURVIVED"
            print(f"- [{tag}] {item['mutant_id']} ({item['issue_ref']}): {item['description']} -> {item['detail']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
