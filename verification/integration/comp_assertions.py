"""Fail-closed invariant assertions for C15 COMP-01..COMP-20 and C03/C05/C07."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

# C07 lock hierarchy ranks (monotonic ascending within a single transaction)
C07_LOCK_ORDER: dict[str, int] = {
    "idempotency": 1,
    "conversations": 2,
    "buyer_goals": 3,
    "listings": 4,
    "offers": 5,
    "proposals": 6,
    "partial_consents": 7,
    "offer_approvals": 8,
}


class CommercialInvariantViolation(AssertionError):
    """Raised when observed C1 API or PG16 database state violates C03/C05/C06/C07/C08/C15."""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise CommercialInvariantViolation(msg)


def _strict_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise CommercialInvariantViolation(f"{name}: expected strict int, got {val!r}")
    return val


def assert_comp_01_stock_race(
    before_stock_kg: int,
    after_stock_kg: int,
    committed_qty_sum_kg: int,
    agreement_count_delta: int,
    buyer_outcomes: Sequence[int],
) -> None:
    b = _strict_int(before_stock_kg, "before_stock_kg")
    a = _strict_int(after_stock_kg, "after_stock_kg")
    c = _strict_int(committed_qty_sum_kg, "committed_qty_sum_kg")
    ag = _strict_int(agreement_count_delta, "agreement_count_delta")
    _req(a >= 0, f"COMP-01 negative remaining stock: {a}")
    _req(c <= b, f"COMP-01 oversell: committed {c}kg > available {b}kg")
    _req(a == b - c, f"COMP-01 stock mismatch: before={b}, committed={c}, after={a}")
    _req(ag <= 1 if c == b else ag >= 0, f"COMP-01 unexpected agreement count delta: {ag}")
    success_http = sum(1 for code in buyer_outcomes if code in (200, 201))
    _req(success_http >= 1 and success_http <= len(buyer_outcomes), f"COMP-01 invalid race HTTP outcomes: {buyer_outcomes}")


def assert_comp_02_goal_cap_race(
    goal_qty_kg: int,
    goal_cap_paise: int,
    ledger_qty_after_kg: int,
    ledger_paise_after: int,
) -> None:
    gq = _strict_int(goal_qty_kg, "goal_qty_kg")
    gc = _strict_int(goal_cap_paise, "goal_cap_paise")
    lq = _strict_int(ledger_qty_after_kg, "ledger_qty_after_kg")
    lp = _strict_int(ledger_paise_after, "ledger_paise_after")
    _req(lq <= gq, f"COMP-02 goal qty exceeded: ledger {lq}kg > cap {gq}kg")
    _req(lp <= gc, f"COMP-02 goal budget exceeded: ledger {lp}p > cap {gc}p")


def assert_comp_03_bilateral_approvals(
    first_state: Mapping[str, Any],
    second_state: Mapping[str, Any],
) -> None:
    _req(first_state.get("offer_state") == "OPEN", f"COMP-03 first approval must keep offer OPEN, got {first_state.get('offer_state')!r}")
    _req(_strict_int(first_state.get("approval_count"), "first.approval_count") == 1, "COMP-03 first approval count != 1")
    _req(_strict_int(first_state.get("agreement_count"), "first.agreement_count") == 0, "COMP-03 first approval created agreement!")
    _req(bool(first_state.get("stock_unchanged")), "COMP-03 first approval mutated stock!")

    _req(second_state.get("offer_state") == "COMMITTED", f"COMP-03 second approval offer_state != COMMITTED: {second_state.get('offer_state')!r}")
    _req(_strict_int(second_state.get("approval_count"), "second.approval_count") == 2, "COMP-03 second approval count != 2")
    _req(_strict_int(second_state.get("agreement_count"), "second.agreement_count") == 1, "COMP-03 expected exactly 1 agreement")
    _req(_strict_int(second_state.get("receipt_count"), "second.receipt_count") == 1, "COMP-03 expected exactly 1 receipt")


def assert_comp_04_idempotency_replay(
    first_resp: Mapping[str, Any],
    replay_resp: Mapping[str, Any],
    conflict_status: int,
    cross_actor_status: int,
    writes_after_first: int,
    writes_after_replay: int,
) -> None:
    _req(
        first_resp.get("recorded_action_outcome") == replay_resp.get("recorded_action_outcome"),
        "COMP-04 replay altered immutable recorded_action_outcome",
    )
    _req(replay_resp.get("replayed") is True, "COMP-04 replay response must mark replayed=True")
    _req(writes_after_replay == writes_after_first, "COMP-04 replay caused duplicate writes")
    _req(conflict_status == 409, f"COMP-04 different payload under same key must return 409, got {conflict_status}")
    _req(cross_actor_status in (403, 404, 200, 201), f"COMP-04 unexpected cross-actor status {cross_actor_status}")


def assert_comp_05_close_vs_commit(
    listing_status_after: str,
    committed_qty_kg: int,
    before_stock_kg: int,
    close_acquired_goal_lock: bool,
) -> None:
    _req(not close_acquired_goal_lock, "COMP-05 VIOLATION (C07): listing closure must NEVER acquire buyer_goals lock")
    _req(committed_qty_kg <= before_stock_kg, "COMP-05 oversell during close/commit race")
    if committed_qty_kg > 0:
        _req(
            listing_status_after in ("CLOSED", "SOLD_OUT"),
            f"COMP-05 expected CLOSED or SOLD_OUT after commit+close, got {listing_status_after!r}",
        )
    else:
        _req(listing_status_after == "CLOSED", f"COMP-05 expected CLOSED when close won, got {listing_status_after!r}")


def assert_comp_06_goal_revision_vs_approval(
    lower_below_ledger_status: int,
    stale_approval_status: int,
    agreements_after: int,
    agreements_before: int,
) -> None:
    _req(lower_below_ledger_status in (409, 422), f"COMP-06 lowering goal below ledger must return 409/422, got {lower_below_ledger_status}")
    _req(stale_approval_status == 409, f"COMP-06 stale goal approval must fail 409, got {stale_approval_status}")
    _req(agreements_after == agreements_before, "COMP-06 stale approval created agreement")


def assert_comp_07_counteroffer_vs_approval(
    terms_version_after: int,
    terms_version_before: int,
    old_version_approve_status: int,
    old_version_agreements: int,
) -> None:
    _req(terms_version_after > terms_version_before, "COMP-07 counteroffer did not increment terms_version")
    _req(old_version_approve_status in (409, 422), f"COMP-07 old-version approval returned {old_version_approve_status}")
    _req(old_version_agreements == 0, "COMP-07 committed agreement against superseded terms_version")


def assert_comp_08_post_lock_expiry(
    blocked_approve_status: int,
    offer_state_after: str,
    agreement_count_after: int,
) -> None:
    _req(blocked_approve_status in (409, 410, 422), f"COMP-08 expired proposal after lock must fail, got {blocked_approve_status}")
    _req(offer_state_after != "COMMITTED", "COMP-08 committed expired offer")
    _req(agreement_count_after == 0, "COMP-08 inserted agreement for expired terms")


def assert_comp_09_prepare_during_closure(
    prepare_status: int,
    get_proposal_effective_status: str,
    decide_status: int,
    offer_count_delta: int,
) -> None:
    _req(prepare_status in (200, 201, 409), f"COMP-09 unexpected prepare status {prepare_status}")
    if prepare_status in (200, 201):
        _req(
            get_proposal_effective_status == "STALE",
            f"COMP-09 effective status on GET must be STALE after closure, got {get_proposal_effective_status!r}",
        )
        _req(decide_status in (409, 422), f"COMP-09 stale proposal decision must fail, got {decide_status}")
    _req(offer_count_delta == 0, "COMP-09 prepare/decision during closure inserted an executable offer")


def assert_comp_10_offer_or_consent_vs_closure(
    closed_insert_statuses: Sequence[int],
    invalid_child_rows: int,
) -> None:
    for st in closed_insert_statuses:
        _req(st in (409, 422), f"COMP-10 offer/consent insert against closed listing must fail 409/422, got {st}")
    _req(invalid_child_rows == 0, f"COMP-10 found {invalid_child_rows} offer/consent rows linked to closed listing")


def assert_comp_11_lost_response_reconciliation(
    replay_envelope: Mapping[str, Any],
    action_get_envelope: Mapping[str, Any],
    unauth_action_envelope: Mapping[str, Any],
    duplicate_agreements: int,
) -> None:
    for label, env in (("replay", replay_envelope), ("get_action", action_get_envelope)):
        _req(
            env.get("recorded_action_outcome") == "PENDING_OTHER_PARTY",
            f"COMP-11 {label}: recorded_action_outcome must preserve PENDING_OTHER_PARTY, got {env.get('recorded_action_outcome')!r}",
        )
        _req(
            env.get("current_offer_state") == "COMMITTED",
            f"COMP-11 {label}: fresh current_offer_state must be COMMITTED, got {env.get('current_offer_state')!r}",
        )
        _req(bool(env.get("agreement_id")), f"COMP-11 {label}: committed envelope must expose agreement_id")
        _req(env.get("current_state_status") == "AVAILABLE", f"COMP-11 {label}: current_state_status != AVAILABLE")

    _req(
        unauth_action_envelope.get("current_state_status") == "UNKNOWN"
        and unauth_action_envelope.get("current_offer_state") is None,
        "COMP-11 unauthorized/unavailable fresh state must report UNKNOWN and null current_offer_state",
    )
    _req(duplicate_agreements == 0, "COMP-11 reconciliation produced duplicate agreements")


def assert_comp_12_partial_consent_race_and_counteroffer(
    consent_race_offers_created: int,
    approve_counter_without_fresh_consent_status: int,
) -> None:
    _req(consent_race_offers_created <= 1, f"COMP-12 same consent bound {consent_race_offers_created} offers (>1)")
    _req(
        approve_counter_without_fresh_consent_status in (409, 422),
        f"COMP-12 buyer approved partial counteroffer without fresh consent (HTTP {approve_counter_without_fresh_consent_status})",
    )


def assert_comp_13_invalid_decisions_and_voice_only(
    rejected_statuses: Sequence[int],
    consequential_deltas: int,
) -> None:
    """Assert invalid, model-only, or ordinary-chat unchallenged voice decisions fail closed."""
    for st in rejected_statuses:
        _req(st in (400, 403, 404, 409, 422), f"COMP-13 invalid/model/ordinary-chat decision returned unexpected HTTP {st}")
    _req(consequential_deltas == 0, "COMP-13 invalid/dismissed/model/ordinary-chat action mutated commercial state")


def _all_guards_true(decision: Mapping[str, Any], keys: Sequence[str]) -> bool:
    return all(decision.get(k) is True for k in keys)


def assert_comp_13_r2_human_and_voice_authorization(
    *,
    manual_human_decision: Mapping[str, Any],
    voice_human_decision: Mapping[str, Any],
    model_decision_statuses: Sequence[int],
    ordinary_chat_assent_statuses: Sequence[int],
    combined_submit_and_approve_status: int,
    combined_consent_and_agreement_status: int,
    offer_submit_created_approval: bool,
    counteroffer_submit_created_approval: bool,
    counteroffer_invalidated_prior_approvals: bool,
    counteroffer_invalidated_prior_consent: bool,
    shared_dialog_combined_backend_decisions: bool,
    unauthorized_consequential_deltas: int,
) -> None:
    """Enforce Final Freeze R2 D04/D07/COMP-13 authorization boundaries:

    - Explicit authenticated human manual authorization: permitted when guards pass.
    - Explicit authenticated evidence-backed human voice authorization: permitted when challenge/consent/evidence/guards pass.
    - Model-generated approvals, ordinary conversational assent without active challenge: prohibited.
    - Offer/counteroffer submit != approval; partial consent != agreement; no combined submit+approve or consent+commit shortcuts.
    - Shared ReviewDialog UX cannot merge distinct backend authorization decisions.
    """
    base_guards = (
        "authenticated",
        "csrf_valid",
        "session_valid",
        "terms_version_matched",
        "expected_hash_matched",
        "not_expired",
        "consent_satisfied",
    )
    m_st = _strict_int(manual_human_decision.get("status"), "manual_human_decision.status")
    if _all_guards_true(manual_human_decision, base_guards):
        _req(m_st == 200, f"COMP-13 valid manual human authorization should succeed 200, got {m_st}")
    else:
        _req(m_st in (401, 403, 404, 409, 422), f"COMP-13 unguarded manual decision must fail closed, got {m_st}")

    voice_guards = base_guards + (
        "recording_consent_explicit",
        "active_challenge_valid",
        "evidence_persisted",
        "explicit_unambiguous_intent",
    )
    v_st = _strict_int(voice_human_decision.get("status"), "voice_human_decision.status")
    if _all_guards_true(voice_human_decision, voice_guards):
        _req(v_st == 200, f"COMP-13 valid evidence-backed human voice authorization should succeed 200, got {v_st}")
    else:
        _req(
            v_st in (400, 401, 403, 404, 409, 422),
            f"COMP-13 voice authorization missing challenge/consent/evidence/guards must fail closed, got {v_st}",
        )

    for st in model_decision_statuses:
        _req(st in (401, 403, 404, 422), f"COMP-13 model-generated approval must be rejected 401/403/404/422, got {st}")
    for st in ordinary_chat_assent_statuses:
        _req(st in (400, 403, 404, 409, 422), f"COMP-13 ordinary chat assent without active challenge must fail, got {st}")

    _req(combined_submit_and_approve_status in (400, 403, 409, 422), "COMP-13 combined submit-and-approve shortcut forbidden")
    _req(combined_consent_and_agreement_status in (400, 403, 409, 422), "COMP-13 combined partial-consent+agreement shortcut forbidden")
    _req(not offer_submit_created_approval, "COMP-13 offer submission must not constitute agreement approval")
    _req(not counteroffer_submit_created_approval, "COMP-13 counteroffer submission must not constitute agreement approval")
    _req(counteroffer_invalidated_prior_approvals, "COMP-13 counteroffer must invalidate prior approvals")
    _req(counteroffer_invalidated_prior_consent, "COMP-13 partial counteroffer must invalidate prior consent")
    _req(not shared_dialog_combined_backend_decisions, "COMP-13 shared ReviewDialog cannot collapse distinct backend authorizations")
    _req(unauthorized_consequential_deltas == 0, "COMP-13 unauthorized decision/shortcut mutated commercial state")


def assert_comp_14_rollback_atomicity(
    injected_failure_status: int,
    second_approvals_count: int,
    agreements_count: int,
    stock_delta_kg: int,
    goal_ledger_delta_paise: int,
    events_delta: int,
    first_approval_still_present: bool,
) -> None:
    _req(injected_failure_status >= 400, f"COMP-14 expected failure status, got {injected_failure_status}")
    _req(second_approvals_count == 0, "COMP-14 second approval persisted despite rollback")
    _req(agreements_count == 0, "COMP-14 agreement persisted despite rollback")
    _req(stock_delta_kg == 0, "COMP-14 stock mutated despite rollback")
    _req(goal_ledger_delta_paise == 0, "COMP-14 goal ledger mutated despite rollback")
    _req(events_delta == 0, "COMP-14 activity events mutated despite rollback")
    _req(first_approval_still_present, "COMP-14 prior first approval record lost on second-approval failure")


def assert_comp_15_restart_persistence(
    agreement_id_before: str,
    agreement_id_after_restart: str,
    replay_agreements_total: int,
) -> None:
    _req(bool(agreement_id_before) and agreement_id_before == agreement_id_after_restart, "COMP-15 agreement lost/changed across restart")
    _req(replay_agreements_total == 1, f"COMP-15 post-restart replay created {replay_agreements_total} agreements")


def assert_comp_16_wishu_generation_cancel_cas(
    late_turn_applied: bool,
    cancelled_status: str,
    draft_version_before: int,
    draft_version_after: int,
) -> None:
    _req(not late_turn_applied, "COMP-16 stale/cancelled Wishu turn mutated draft")
    _req(cancelled_status in ("CANCELLED", "COMPLETED"), f"COMP-16 invalid turn status {cancelled_status!r}")
    if cancelled_status == "CANCELLED":
        _req(draft_version_after == draft_version_before, "COMP-16 cancelled turn bumped draft version")


def assert_comp_17_lock_order_and_retry(
    lock_sequences: Sequence[Sequence[str]],
    error_bodies: Sequence[str],
    private_budget_canary: str | None = None,
) -> None:
    for seq in lock_sequences:
        ranks = []
        for tbl in seq:
            _req(tbl in C07_LOCK_ORDER, f"COMP-17 unknown/unaudited table lock: {tbl!r}")
            ranks.append(C07_LOCK_ORDER[tbl])
        _req(ranks == sorted(ranks), f"COMP-17 lock hierarchy violation (out of C07 order): {list(seq)}")
    for body in error_bodies:
        low = body.casefold()
        _req("traceback" not in low and "sqlalchemy" not in low, "COMP-17 leaked stack/SQL trace in error")
        if private_budget_canary:
            _req(private_budget_canary not in body, "COMP-17 leaked private budget canary in error")


def assert_comp_18_expiry_renew_replace_sold_out(
    renew_expired_status: int,
    old_offer_revived: bool,
    replacement_listing_id: str,
    original_listing_id: str,
    sold_out_status: str,
) -> None:
    _req(renew_expired_status in (409, 422), f"COMP-18 renewing expired listing must fail, got {renew_expired_status}")
    _req(not old_offer_revived, "COMP-18 renewal resurrected expired offer")
    _req(bool(replacement_listing_id) and replacement_listing_id != original_listing_id, "COMP-18 replacement reused original listing_id")
    _req(sold_out_status == "SOLD_OUT", f"COMP-18 zero remaining stock status must be SOLD_OUT, got {sold_out_status!r}")


def assert_comp_19_goalless_and_no_payment_delivery(
    stock_before_kg: int,
    stock_after_kg: int,
    agreed_qty_kg: int,
    bypass_goal_link_status: int,
    receipt_payload: Mapping[str, Any],
) -> None:
    _req(stock_after_kg == stock_before_kg - agreed_qty_kg, "COMP-19 goal-less agreement stock mismatch")
    _req(bypass_goal_link_status in (403, 409, 422), f"COMP-19 dropping goal link succeeded unexpectedly: {bypass_goal_link_status}")
    for forbidden in ("payment_verified", "payment_status", "delivery_verified", "escrow_id"):
        _req(forbidden not in receipt_payload, f"COMP-19 invented payment/delivery claim in receipt: {forbidden!r}")


def assert_comp_20_frozen_golden_partial_agreement(
    listing_remaining_after_first_kg: int,
    listing_initial_kg: int,
    listing_remaining_after_second_kg: int,
    listing_status_after_second: str,
    agreement_total_paise: int,
    goal_original_cap_paise: int,
    goal_agreed_qty_kg: int,
    goal_remaining_qty_kg: int,
    goal_derived_remaining_cap_paise: int,
) -> None:
    _req(listing_remaining_after_first_kg == listing_initial_kg, "COMP-20 first approval changed seller A stock")
    _req(listing_remaining_after_second_kg == 0 and listing_status_after_second == "SOLD_OUT", "COMP-20 seller A stock != 0 SOLD_OUT after commit")
    _req(agreement_total_paise == 750_000, f"COMP-20 A300@25 total expected 750000p, got {agreement_total_paise}")
    _req(goal_original_cap_paise == 1_280_000, "COMP-20 original confirmed cap ₹12,800 mutated instead of retained")
    _req(goal_agreed_qty_kg == 300 and goal_remaining_qty_kg == 200, "COMP-20 expected 300kg agreed / 200kg remaining")
    _req(
        goal_derived_remaining_cap_paise == 530_000,
        f"COMP-20 derived remaining cap expected 530000p (₹5,300), got {goal_derived_remaining_cap_paise}",
    )
