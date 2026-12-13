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


def _strict_int(val: Any, name: str, *, min_value: int | None = None) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise CommerceContractViolation(f"{name}: expected strict int, got {val!r}")
    if min_value is not None and val < min_value:
        raise CommerceContractViolation(f"{name}: value {val} < minimum {min_value}")
    return val


def _parse_iso_day(raw: Any, label: str) -> date:
    if not isinstance(raw, str) or not raw.strip():
        raise CommerceContractViolation(f"{label}: expected ISO YYYY-MM-DD date string, got {raw!r}")
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError as exc:
        raise CommerceContractViolation(f"{label}: invalid ISO date {raw!r}") from exc


def assert_farmer_utility_and_publish_without_evidence(
    *,
    qty_kg: int,
    ask_rate_paise_per_kg: int,
    entered_expenses_paise: int | None,
    comparison_response: Mapping[str, Any],
    draft_version_before_reject: int,
    draft_version_after_reject: int,
    publish_status_when_market_unavailable: int,
    listing_grade_info: Mapping[str, Any] | None = None,
) -> None:
    q = _strict_int(qty_kg, "qty_kg", min_value=1)
    r = _strict_int(ask_rate_paise_per_kg, "ask_rate_paise_per_kg", min_value=1)
    expected_gross = q * r
    _req(_strict_int(comparison_response.get("gross_paise"), "gross_paise", min_value=1) == expected_gross, "COMM-01 gross != qty*ask")
    _req("profit" not in str(comparison_response).casefold(), "COMM-01 farmer proceeds must never be labeled profit (C08)")
    if entered_expenses_paise is None:
        _req(
            comparison_response.get("net_proceeds_paise") is None
            and comparison_response.get("expenses_known") is False,
            "COMM-01 unknown expenses must remain distinct from zero (net_proceeds_paise=null)",
        )
    else:
        exp_net = expected_gross - _strict_int(entered_expenses_paise, "entered_expenses_paise", min_value=0)
        _req(
            _strict_int(comparison_response.get("net_proceeds_paise"), "net_proceeds_paise") == exp_net,
            f"COMM-01 net_proceeds mismatch: expected {exp_net}, got {comparison_response.get('net_proceeds_paise')}",
        )
    _req(draft_version_after_reject == draft_version_before_reject, "COMM-01 rejecting market recommendation mutated draft")
    _req(publish_status_when_market_unavailable in (200, 201), "COMM-01 farmer must still publish when market UNAVAILABLE")
    if listing_grade_info is not None:
        if listing_grade_info.get("declared_grade") and listing_grade_info.get("grade_verified") is True and not listing_grade_info.get("verifier_id"):
            raise CommerceContractViolation("COMM-01 seller-declared grade cannot be marked grade_verified=True without verifier")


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
    expected_extra_budget_for_full_paise: int | None = None,
    physical_shortfall_kg: int | None = None,
) -> None:
    _req(goal_revision_after_preview == goal_revision_before_preview, "COMM-03 pure recovery-preview mutated goal revision")
    # Must positively assert read_only=True (reject missing/None/False!)
    _req(preview_payload.get("read_only") is True, "COMM-03 recovery preview missing positive read_only=True confirmation")
    if expected_extra_budget_for_full_paise is not None:
        actual_extra = _strict_int(preview_payload.get("extra_budget_for_full_paise"), "extra_budget_for_full_paise", min_value=0)
        _req(
            actual_extra == expected_extra_budget_for_full_paise,
            f"COMM-03 extra_budget_for_full_paise mismatch: expected {expected_extra_budget_for_full_paise}, got {actual_extra}",
        )
    if physical_shortfall_kg is not None and physical_shortfall_kg > 0:
        _req(
            preview_payload.get("additional_budget_completes_goal") is False,
            "COMM-03 physical supply deficit cannot claim increasing budget alone completes goal",
        )

    g_cost = _strict_int(goods_cost_paise, "goods_cost_paise", min_value=0)
    if additional_costs_paise is None:
        _req(
            _strict_int(buyer_expense_comparison.get("goods_cost_paise"), "buyer_expense_comparison.goods_cost_paise", min_value=0) == g_cost
            and buyer_expense_comparison.get("total_with_additional_paise") is None,
            "COMM-03 unknown buyer additional costs must not coerce to 0",
        )
    else:
        add_cost = _strict_int(additional_costs_paise, "additional_costs_paise", min_value=0)
        _req(
            _strict_int(buyer_expense_comparison.get("goods_cost_paise"), "goods_cost_paise", min_value=0) == g_cost
            and _strict_int(buyer_expense_comparison.get("total_with_additional_paise"), "total_with_additional_paise", min_value=0)
            == g_cost + add_cost,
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
    published_listing_ids: Sequence[str] = (),
) -> None:
    """Enforce strict QuoteId subset membership, non-executability, clean goal cloning & public demand secrecy (T04)."""
    confirmed_list = list(confirmed_quote_ids)
    unconfirmed_list = list(unconfirmed_quote_ids)
    confirmed_set = set(confirmed_list)
    unconfirmed_set = set(unconfirmed_list)

    _req(len(confirmed_list) == len(confirmed_set), "COMM-04 duplicate IDs in confirmed_quote_ids")
    _req(len(unconfirmed_list) == len(unconfirmed_set), "COMM-04 duplicate IDs in unconfirmed_quote_ids")
    _req(not (confirmed_set & unconfirmed_set), "COMM-04 inconsistent input: quote ID present in both confirmed and unconfirmed")

    raw_selected = quote_plan_response.get("selected_quote_ids")
    _req(isinstance(raw_selected, list), "COMM-04 selected_quote_ids must be a list")
    selected_set = set(raw_selected)
    _req(len(raw_selected) == len(selected_set), "COMM-04 duplicate quote IDs in selected_quote_ids")
    _req(not (selected_set & unconfirmed_set), "COMM-04 unconfirmed quote row entered quote plan")
    unknown_selected = selected_set - confirmed_set
    _req(not unknown_selected, f"COMM-04 unknown/unconfirmed quote IDs selected: {sorted(unknown_selected)}")
    if published_listing_ids:
        _req(not (selected_set & set(published_listing_ids)), "COMM-04 QuoteId collided with published ListingId")

    _req(quote_plan_response.get("executable") is False, "COMM-04 private quote plan must never be executable")
    _req(not quote_plan_response.get("listing_ids"), "COMM-04 quote plan mixed executable ListingIds")
    _req(not quote_plan_response.get("authorizes_agreement", False), "COMM-04 quote plan cannot authorize marketplace agreement")
    _req(not quote_plan_response.get("offer_id") and not quote_plan_response.get("agreement_id"), "COMM-04 quote plan cannot reference offer_id/agreement_id")

    _req(
        bool(cloned_goal_payload.get("id"))
        and cloned_goal_payload.get("id") != original_goal_id
        and cloned_goal_payload.get("cloned_from_id") == original_goal_id,
        "COMM-04 cloned goal missing distinct ID or cloned_from_id link",
    )
    for stale_field in ("reused_consent_ids", "reused_approval_ids", "reused_offer_ids", "reused_agreement_ids"):
        _req(not cloned_goal_payload.get(stale_field), f"COMM-04 cloned goal inherited {stale_field}")
    _req(not cloned_goal_payload.get("stale_price_inherited", False), "COMM-04 cloned goal inherited stale prices")
    if "committed_qty_kg" in cloned_goal_payload:
        _req(_strict_int(cloned_goal_payload["committed_qty_kg"], "cloned_goal.committed_qty_kg") == 0, "COMM-04 cloned goal has nonzero committed_qty_kg")
    if "committed_paise" in cloned_goal_payload:
        _req(_strict_int(cloned_goal_payload["committed_paise"], "cloned_goal.committed_paise") == 0, "COMM-04 cloned goal has nonzero committed_paise")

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
    variety: str | None = None,
    grade: str | None = None,
    reference_date: date | None = None,
) -> None:
    """Enforce C08/G03 provenance, freshness, comparable thresholds, and numeric alignment (T06)."""
    kind = market_ref_payload.get("kind")
    _req(
        kind in ("RECENT_CACHED", "LIVE", "HISTORICAL", "INDICATIVE", "UNAVAILABLE"),
        f"COMM-05 invalid MarketReference.kind: {kind!r}",
    )
    _req(not market_ref_payload.get("simulated", False), "COMM-05 simulated market price forbidden")
    _req(not market_ref_payload.get("fabricated_grade_premium", False), "COMM-05 invented grade premium forbidden")

    if kind in ("RECENT_CACHED", "LIVE", "HISTORICAL"):
        for req_k in ("source", "source_ref", "commodity", "geographic_scope", "unit"):
            _req(bool(market_ref_payload.get(req_k)), f"COMM-05 missing provenance field {req_k!r}")

        obs_day = _parse_iso_day(
            market_ref_payload.get("observed_on") or market_ref_payload.get("observed_date_max"),
            "market_ref.observed_on",
        )
        ret_raw = market_ref_payload.get("retrieval_date") or market_ref_payload.get("retrieved_at")
        _req(bool(ret_raw), "COMM-05 missing retrieval_date/retrieved_at provenance")
        _parse_iso_day(ret_raw, "market_ref.retrieval_date")

        if reference_date is not None:
            _req(obs_day <= reference_date, f"COMM-05 future-dated observation rejected: {obs_day} > {reference_date}")
            age_days = (reference_date - obs_day).days
            if kind in ("RECENT_CACHED", "LIVE"):
                _req(age_days <= 3, f"COMM-05 stale observation ({age_days}d > 3d) cannot be labeled {kind!r}")
            elif kind == "HISTORICAL":
                _req(age_days <= 30, f"COMM-05 expired cache ({age_days}d > 30d) cannot be labeled HISTORICAL")

        if "min_paise_per_kg" in market_ref_payload or "modal_paise_per_kg" in market_ref_payload or "max_paise_per_kg" in market_ref_payload:
            p_min = _strict_int(market_ref_payload.get("min_paise_per_kg"), "min_paise_per_kg", min_value=1)
            p_mod = _strict_int(market_ref_payload.get("modal_paise_per_kg"), "modal_paise_per_kg", min_value=1)
            p_max = _strict_int(market_ref_payload.get("max_paise_per_kg"), "max_paise_per_kg", min_value=1)
            _req(p_min <= p_mod <= p_max, f"COMM-05 invalid price ordering: {p_min} <= {p_mod} <= {p_max}")

        if kind == "HISTORICAL":
            cnt = _strict_int(market_ref_payload.get("sample_count"), "sample_count", min_value=1)
            _req(cnt >= 3, f"COMM-05 HISTORICAL median requires >=3 comparable observations, got {cnt}")

    if rows_for_reference_check is not None and commodity and reference_date:
        ref = evaluate_comparable_evidence(
            rows_for_reference_check,
            commodity=commodity,
            variety=variety,
            grade=grade,
            reference_date=reference_date,
        )
        avail = ref["availability"]
        if avail == "UNAVAILABLE":
            _req(kind == "UNAVAILABLE", f"COMM-05 expected UNAVAILABLE when comparable evidence insufficient/stale, got {kind!r}")
        elif avail == "NEEDS_VARIETY_OR_GRADE_SELECTION":
            _req(
                kind in ("INDICATIVE", "UNAVAILABLE"),
                f"COMM-05 incompatible varieties/grades must never be merged into {kind!r}",
            )
        elif avail in ("RECENT_CACHED", "HISTORICAL") and kind == avail:
            if "median_modal_paise_per_kg" in market_ref_payload:
                _req(
                    _strict_int(market_ref_payload["median_modal_paise_per_kg"], "median_modal_paise_per_kg")
                    == ref["median_modal_paise_per_kg"],
                    "COMM-05 median_modal_paise_per_kg mismatches independent market reference validator",
                )


def run_commerce_market_suite(config: TargetConfig, *, driver=None) -> tuple[dict[str, Any], int]:
    case_ids = ("OBL_COMM_01", "OBL_COMM_02", "OBL_COMM_03", "OBL_COMM_04", "OBL_COMM_05")
    if driver is not None:
        case_ids += ("C1_UNIT_MONEY_BOUNDS", "C1_UNIT_DECIMAL_CONVERSION", "C1_ORACLE_BATCH", "C1_MARKET_INTEGRATION")
    recorder = SuiteRunRecorder(
        suite_name="c1_commerce_and_market",
        scope="C1_COMMERCE_MARKET",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=case_ids,
    )
    try:
        config.require_mutation_allowed()
        ident = UserSessionClient(config, label="comm_preflight").verify_target_identity()
        svc = ident.get("service") or ident.get("app")
        recorder.application_service = str(svc).strip() if svc else config.expected_service
    except BlockedExternalDependency as exc:
        for cid in case_ids:
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
        return recorder.summarize()

    if driver is not None:
        from . import live_utility
        if driver.config != config:
            raise ValueError("Utility suite target mismatch")
        return live_utility.run(driver,recorder,case_ids)

    for cid in case_ids:
        recorder.record_case(
            cid,
            "NOT_RUN",
            error="Supply the exact local candidate driver for commerce probes.",
        )
    return recorder.summarize()
