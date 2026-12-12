"""Farmer/buyer Tier A & Tier B utility, production-oracle bridge, and market application contracts (G03/G04/G05/G06)."""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping, Sequence

from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import SuiteRunRecorder
from verification.market.validator import evaluate_comparable_evidence
from verification.oracle.comparator import compare_batch_payload


class CommerceContractViolation(AssertionError):
    """Raised when farmer/buyer calculation, recovery, quote, demand, or market contract fails."""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise CommerceContractViolation(msg)


def _strict_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise CommerceContractViolation(f"{name}: expected strict int, got {val!r}")
    return val


def assert_farmer_utility_and_publish_without_evidence(
    *,
    qty_kg: int,
    ask_rate_paise_per_kg: int,
    entered_expenses_paise: int | None,
    comparison_response: Mapping[str, Any],
    draft_version_before_reject: int,
    draft_version_after_reject: int,
    publish_status_when_market_unavailable: int,
) -> None:
    q = _strict_int(qty_kg, "qty_kg")
    r = _strict_int(ask_rate_paise_per_kg, "ask_rate_paise_per_kg")
    expected_gross = q * r
    _req(_strict_int(comparison_response.get("gross_paise"), "gross_paise") == expected_gross, "COMM-01 gross != qty*ask")
    _req("profit" not in str(comparison_response).casefold(), "COMM-01 farmer proceeds must never be labeled profit (C08)")
    if entered_expenses_paise is None:
        _req(
            comparison_response.get("net_proceeds_paise") is None
            and comparison_response.get("expenses_known") is False,
            "COMM-01 unknown expenses must remain distinct from zero (net_proceeds_paise=null)",
        )
    else:
        exp_net = expected_gross - _strict_int(entered_expenses_paise, "entered_expenses_paise")
        _req(
            _strict_int(comparison_response.get("net_proceeds_paise"), "net_proceeds_paise") == exp_net,
            f"COMM-01 net_proceeds mismatch: expected {exp_net}, got {comparison_response.get('net_proceeds_paise')}",
        )
    _req(draft_version_after_reject == draft_version_before_reject, "COMM-01 rejecting market recommendation mutated draft")
    _req(publish_status_when_market_unavailable in (200, 201), "COMM-01 farmer must still publish when market UNAVAILABLE")


def assert_c1_allocator_bridge(batch_payload: Mapping[str, Any]) -> dict[str, Any]:
    """Run C1 /buyer/goals/{id}/plan batch results through Module 1 independent oracle comparator."""
    report = compare_batch_payload(batch_payload)
    if report["failed_cases"] > 0:
        raise CommerceContractViolation(
            f"COMM-02 production allocator failed {report['failed_cases']}/{report['total_cases']} oracle cases"
        )
    return report


def assert_recovery_and_buyer_expenses(
    *,
    goal_revision_before_preview: int,
    goal_revision_after_preview: int,
    preview_payload: Mapping[str, Any],
    buyer_expense_comparison: Mapping[str, Any],
    goods_cost_paise: int,
    additional_costs_paise: int | None,
) -> None:
    _req(goal_revision_after_preview == goal_revision_before_preview, "COMM-03 pure recovery-preview mutated goal revision")
    _req(preview_payload.get("read_only") is not False, "COMM-03 recovery preview flagged mutating")
    if additional_costs_paise is None:
        _req(
            buyer_expense_comparison.get("total_with_additional_paise") is None,
            "COMM-03 unknown buyer additional costs must not coerce to 0",
        )
    else:
        _req(
            _strict_int(buyer_expense_comparison.get("goods_cost_paise"), "goods_cost_paise") == goods_cost_paise
            and _strict_int(buyer_expense_comparison.get("total_with_additional_paise"), "total_with_additional_paise")
            == goods_cost_paise + additional_costs_paise,
            "COMM-03 buyer goods vs entered additional cost arithmetic mismatch",
        )


def assert_quotes_clone_and_demand_contracts(
    *,
    quote_plan_response: Mapping[str, Any],
    confirmed_quote_ids: Sequence[str],
    unconfirmed_quote_ids: Sequence[str],
    cloned_goal_payload: Mapping[str, Any],
    original_goal_id: str,
    public_demand_payload: Mapping[str, Any],
    private_canary: str,
    farmer_opportunities_payload: Sequence[Mapping[str, Any]],
) -> None:
    selected_q = set(quote_plan_response.get("selected_quote_ids", []))
    _req(not (selected_q & set(unconfirmed_quote_ids)), "COMM-04 unconfirmed quote row entered quote plan")
    _req(quote_plan_response.get("executable") is False, "COMM-04 private quote plan must never be executable")
    _req(not quote_plan_response.get("listing_ids"), "COMM-04 quote plan mixed executable ListingIds")
    _req(bool(confirmed_quote_ids) or not selected_q, "COMM-04 unexpected quote IDs selected")

    _req(
        cloned_goal_payload.get("id") != original_goal_id and cloned_goal_payload.get("cloned_from_id") == original_goal_id,
        "COMM-04 cloned goal missing distinct ID or cloned_from_id link",
    )
    _req(not cloned_goal_payload.get("reused_consent_ids"), "COMM-04 cloned goal reused old partial consent")
    _req(
        private_canary not in str(public_demand_payload)
        and "budget_paise" not in public_demand_payload
        and "supplier_mode" not in public_demand_payload,
        "COMM-04 public demand exposed private goal cap/exclusions",
    )
    for opp in farmer_opportunities_payload:
        _req(opp.get("status") == "PUBLISHED", "COMM-04 farmer opportunities included non-PUBLISHED demand")


def assert_market_application_contract(
    *,
    market_ref_payload: Mapping[str, Any],
    rows_for_reference_check: Sequence[Mapping[str, Any]] | None = None,
    commodity: str | None = None,
    reference_date: date | None = None,
) -> None:
    kind = market_ref_payload.get("kind")
    _req(
        kind in ("RECENT_CACHED", "LIVE", "HISTORICAL", "INDICATIVE", "UNAVAILABLE"),
        f"COMM-05 invalid MarketReference.kind: {kind!r}",
    )
    _req(not market_ref_payload.get("simulated", False), "COMM-05 simulated market price forbidden")
    _req(not market_ref_payload.get("fabricated_grade_premium", False), "COMM-05 invented grade premium forbidden")
    if kind in ("RECENT_CACHED", "LIVE", "HISTORICAL"):
        for req_k in ("source", "geographic_scope", "unit"):
            _req(bool(market_ref_payload.get(req_k)), f"COMM-05 missing provenance field {req_k!r}")
        if kind == "HISTORICAL":
            cnt = _strict_int(market_ref_payload.get("sample_count"), "sample_count")
            _req(cnt >= 3, f"COMM-05 HISTORICAL median requires >=3 comparable observations, got {cnt}")
    if rows_for_reference_check is not None and commodity and reference_date:
        ref = evaluate_comparable_evidence(rows_for_reference_check, commodity=commodity, reference_date=reference_date)
        if ref["availability"] == "UNAVAILABLE":
            _req(kind == "UNAVAILABLE", f"COMM-05 expected UNAVAILABLE when <3 historical keys, got {kind!r}")


def run_commerce_market_suite(config: TargetConfig) -> tuple[dict[str, Any], int]:
    case_ids = ("OBL_COMM_01", "OBL_COMM_02", "OBL_COMM_03", "OBL_COMM_04", "OBL_COMM_05")
    recorder = SuiteRunRecorder(
        suite_name="c1_commerce_and_market",
        scope="C1_COMMERCE_MARKET",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=case_ids,
    )
    try:
        config.require_mutation_allowed()
        UserSessionClient(config, label="comm_preflight").verify_target_identity()
    except BlockedExternalDependency as exc:
        for cid in case_ids:
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
        return recorder.summarize()

    for cid in case_ids:
        recorder.record_case(
            cid,
            "NOT_RUN",
            error="Awaiting confirmed C1 OpenAPI payload binding for automated end-to-end commercial contract execution.",
        )
    return recorder.summarize()
