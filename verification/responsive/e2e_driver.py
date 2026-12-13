"""Two-role isolated Playwright E2E driver & assertions (G01-G10, B12, C12, C13, C15)."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import SuiteRunRecorder
from verification.responsive.validator import (
    evaluate_browser_results,
    load_and_validate_checklist,
    load_and_validate_viewports,
)


DESIGN_REVIEW_REFERENCES: tuple[str, ...] = (
    "https://github.com/ibelick/ui-skills",
    "https://github.com/emilkowalski/skills",
    "https://github.com/Leonxlnx/taste-skill",
)
REQUIRED_CUSTOMER_NAV_MODES = frozenset({"mobile_central_mic", "desktop_panel", "compact_drawer"})


class TwoRoleE2EViolation(AssertionError):
    """Raised when two-role E2E journey, fallback, account-switch, or UI safety invariant fails."""


@dataclass(frozen=True)
class SelectorMap:
    """Explicit caller-supplied C1 DOM selectors (never guessed or invented by toolkit)."""

    selectors: Mapping[str, str] = field(default_factory=dict)

    REQUIRED_KEYS = (
        "register_form",
        "seller_listing_review",
        "buyer_goal_form",
        "recovery_card",
        "partial_consent_dialog",
        "offer_inbox",
        "approval_button",
        "reject_button",
        "receipt_panel",
        "logout_button",
    )

    def validate(self) -> None:
        missing = [k for k in self.REQUIRED_KEYS if not isinstance(self.selectors.get(k), str) or not self.selectors[k].strip()]
        if missing:
            raise BlockedExternalDependency(
                "C1_SELECTOR_MAP_INCOMPLETE",
                f"Missing verified C1 DOM selectors (do not invent selectors): {missing}",
            )


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise TwoRoleE2EViolation(msg)


def assert_e2e_two_role_journey(
    *,
    demo_role_switcher_present: bool,
    first_approval_offer_state: str,
    counteroffer_invalidated_prior: bool,
    agreement_committed: bool,
    remaining_goal_qty_kg: int,
    derived_remaining_cap_paise: int,
    canonical_readback_present: bool,
    receipt_terms_match: bool,
) -> None:
    _req(not demo_role_switcher_present, "E2E-01 prohibited fixture role-switch bar detected in acceptance mode")
    _req(first_approval_offer_state == "OPEN", f"E2E-01 first approval committed prematurely: {first_approval_offer_state!r}")
    _req(counteroffer_invalidated_prior, "E2E-01 counteroffer did not invalidate prior terms approval")
    _req(agreement_committed, "E2E-01 dual independent approvals did not commit agreement")
    _req(remaining_goal_qty_kg == 200, f"E2E-01 remaining goal qty expected 200kg, got {remaining_goal_qty_kg}")
    _req(derived_remaining_cap_paise == 530_000, f"E2E-01 derived remaining cap expected 530000p, got {derived_remaining_cap_paise}")
    _req(canonical_readback_present and receipt_terms_match, "E2E-01 bilingual canonical readback missing or mismatched")


def assert_e2e_fallback_and_security(
    *,
    ai_disabled_flow_completed: bool,
    mic_denied_fallback_usable: bool,
    tts_absent_text_preserved: bool,
    missing_market_publish_succeeded: bool,
    storage_keys_after_logout: Sequence[str],
    escape_key_triggered_approval: bool,
    customer_admin_route_denied: bool,
    private_budget_canary: str,
    rendered_public_text_blobs: Sequence[str],
) -> None:
    _req(ai_disabled_flow_completed, "E2E-02 structured UI journey failed when AI disabled")
    _req(mic_denied_fallback_usable, "E2E-02 mic denial blocked typed structured workflow")
    _req(tts_absent_text_preserved, "E2E-02 TTS failure hid canonical written text")
    _req(missing_market_publish_succeeded, "E2E-02 missing market data blocked farmer publish")
    _req(not storage_keys_after_logout, f"E2E-02 private browser storage retained after logout/switch: {list(storage_keys_after_logout)}")
    _req(not escape_key_triggered_approval, "E2E-02 CRITICAL: Escape key dismissal triggered approval")
    _req(customer_admin_route_denied, "E2E-02 customer was not denied access to /admin")
    for idx, blob in enumerate(rendered_public_text_blobs):
        _req(private_budget_canary not in blob, f"E2E-02 private budget canary exposed in public DOM/screenshot text[{idx}]")


def verify_screenshots_root_confined(
    screenshot_entries: Sequence[Mapping[str, Any]],
    *,
    evidence_root: Path,
) -> dict[str, Any]:
    """Ensure captured screenshots stay inside evidence_root with valid SHA-256 digests."""
    browser_payload = {
        "browser_executed": True,
        "results": [
            {
                "check_id": e["check_id"],
                "viewport_id": e["viewport_id"],
                "status": e.get("status", "PASS"),
                **({k: v for k, v in e.items() if k not in ("check_id", "viewport_id", "status", "path", "sha256")}),
            }
            for e in screenshot_entries
        ],
        "evidence_inventory": [
            {"check_id": e["check_id"], "viewport_id": e["viewport_id"], "path": e["path"], "sha256": e["sha256"]}
            for e in screenshot_entries
        ],
    }
    return evaluate_browser_results(browser_payload, base_dir=evidence_root, verify_files_exist=True)


def assert_u01_responsive_multi_profile_and_a11y(
    *,
    tested_widths_px: Sequence[int],
    tiled_profiles_count: int,
    portrait_and_landscape_verified: bool,
    zoom_200_overflow_px: int,
    horizontal_overflow_px: int,
    keyboard_navigation_ok: bool,
    focus_visible_ok: bool,
    safe_area_ok: bool,
    native_scripts_unclipped: bool,
    contrast_aa_verified: bool,
    min_touch_target_px: float,
    primary_mic_target_px: float,
    reduced_motion_respected: bool,
    customer_routes_with_wishu: bool,
    nav_modes_supported: Sequence[str],
    design_skill_runtime_deps_added: bool = False,
) -> None:
    """U01/D06: Responsive shell, 5 widths, 2 tiled profiles, zoom/a11y/touch/reduced-motion & docs-only skills."""
    _req(set(tested_widths_px) >= {360, 390, 768, 1024, 1440}, f"U01 missing required widths: {tested_widths_px}")
    _req(tiled_profiles_count >= 2, "U01 requires >=2 independent tiled browser profiles")
    _req(portrait_and_landscape_verified, "U01 portrait and landscape orientations required")
    _req(zoom_200_overflow_px == 0 and horizontal_overflow_px == 0, "U01 horizontal overflow at 100%/200% zoom")
    _req(keyboard_navigation_ok and focus_visible_ok and safe_area_ok, "U01 keyboard/focus/safe-area check failed")
    _req(native_scripts_unclipped and contrast_aa_verified, "U01 native Telugu/Hindi glyphs clipped or contrast failed")
    _req(min_touch_target_px >= 44.0 and primary_mic_target_px >= 56.0, "U01 touch target <44px or mic <56px")
    _req(reduced_motion_respected, "U01 prefers-reduced-motion not respected")
    _req(customer_routes_with_wishu, "U01 persistent Wishu entry missing on customer routes")
    _req(set(nav_modes_supported) >= set(REQUIRED_CUSTOMER_NAV_MODES), "U01 missing mobile mic / desktop panel / compact drawer")
    _req(not design_skill_runtime_deps_added, "U01 design review reference repos cannot become runtime dependencies")


def assert_u02_my_plan_advisory_and_review_dialog(
    *,
    plan_payload: Mapping[str, Any],
    backend_totals_matched: bool,
    stock_reserved: bool,
    traditional_checkout_present: bool,
    review_dialog_partial_consent_distinct: bool,
    review_dialog_manual_fallback_preserved_context: bool,
) -> None:
    """U02/D06/D07: Advisory My Plan exact server totals/recovery, no reservation/checkout, split ReviewDialog actions."""
    _req(plan_payload.get("advisory_only") is True, "U02 My Plan must declare advisory_only=True")
    _req("shortfall_kg" in plan_payload and "supplier_exclusions" in plan_payload, "U02 My Plan missing shortage/exclusion display")
    _req(backend_totals_matched, "U02 UI plan totals diverged from authoritative backend calculations")
    _req(not stock_reserved, "U02 My Plan forbidden stock reservation detected")
    _req(not traditional_checkout_present, "U02 traditional e-commerce checkout forbidden in My Plan")
    _req(review_dialog_partial_consent_distinct, "U02 ReviewDialog combined partial consent with agreement approval")
    _req(review_dialog_manual_fallback_preserved_context, "U02 voice->manual fallback dropped valid review context")


def assert_u03_orders_committed_receipts_only(
    *,
    orders_items: Sequence[Mapping[str, Any]],
    buyer_receipt: Mapping[str, Any],
    seller_receipt: Mapping[str, Any],
    buyer_private_progress_exposed_to_seller: bool,
) -> None:
    """U03/D06/D07: Orders shows COMMITTED agreements only, identical canonical receipts, no paid/delivery claims."""
    _req(len(orders_items) >= 1, "U03 Orders list empty during committed receipt check")
    for idx, ord_item in enumerate(orders_items):
        _req(ord_item.get("state") == "COMMITTED", f"U03 Orders[{idx}] included non-COMMITTED item state={ord_item.get('state')!r}")
        for bad in ("payment_verified", "delivery_verified", "paid", "delivered"):
            _req(bad not in ord_item, f"U03 Orders[{idx}] invented payment/delivery claim {bad!r}")
    for shared_k in ("agreement_id", "qty_kg", "rate_paise_per_kg", "total_paise", "terms_hash"):
        _req(buyer_receipt.get(shared_k) == seller_receipt.get(shared_k), f"U03 canonical receipt mismatch on {shared_k!r}")
    _req(not buyer_private_progress_exposed_to_seller, "U03 buyer private goal progress exposed to seller")


def assert_u04_my_history_search_filter_and_privacy(
    *,
    filters_available: Sequence[str],
    search_supported: bool,
    pagination_supported: bool,
    retention_controls_present: bool,
    original_and_corrected_distinct: bool,
    cross_role_or_private_budget_leaked: bool,
) -> None:
    """U04/D03: My History filter/search/pagination/retention controls without cross-role leakage."""
    req_filters = {"All", "Conversations", "Offers", "Decisions", "Agreements"}
    _req(set(filters_available) >= req_filters, f"U04 My History missing filters: {sorted(req_filters - set(filters_available))}")
    _req(search_supported and pagination_supported and retention_controls_present, "U04 My History missing search/pagination/retention controls")
    _req(original_and_corrected_distinct, "U04 My History collapsed original STT and corrected text")
    _req(not cross_role_or_private_budget_leaked, "U04 My History leaked cross-account evidence or private buyer budget")


def assert_u05_truthful_async_states_no_fixtures(
    *,
    observed_states: Sequence[str],
    fixture_bar_present: bool,
    pin_1234_shortcut_present: bool,
    canned_voice_replies_present: bool,
) -> None:
    """U05/D06: Real async states without FixtureBar, PIN 1234 shortcut, or canned voice replies."""
    req_states = {"loading", "empty", "stale", "expired", "failed", "cancelled", "pending", "unknown", "committed"}
    missing = req_states - {str(s).strip().casefold() for s in observed_states}
    _req(not missing, f"U05 missing required truthful UI states: {sorted(missing)}")
    _req(not fixture_bar_present, "U05 FixtureBar prohibited in built application")
    _req(not pin_1234_shortcut_present, "U05 PIN 1234 demo shortcut prohibited")
    _req(not canned_voice_replies_present, "U05 canned Wishu fixture replies prohibited")


def run_two_role_browser_suite(
    config: TargetConfig,
    *,
    selector_map: SelectorMap | None = None,
) -> tuple[dict[str, Any], int]:
    case_ids = ("OBL_E2E_01", "OBL_E2E_02", "OBL_E2E_03", "U01", "U02", "U03", "U04", "U05")
    recorder = SuiteRunRecorder(
        suite_name="c1_browser_e2e",
        scope="C1_BROWSER_E2E",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=case_ids,
    )
    try:
        config.require_mutation_allowed()
        if selector_map is None and (url := os.getenv("MANDIVOICE_BROWSER_DISPOSABLE_URL")):
            from . import live_checkout
            return live_checkout.run(config,recorder,case_ids,url)
        if selector_map is None:
            raise BlockedExternalDependency("C1_SELECTOR_MAP_MISSING", "No verified C1 DOM SelectorMap supplied.")
        selector_map.validate()
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except ImportError as exc:
            raise BlockedExternalDependency("BROWSER_AUTOMATION_UNAVAILABLE", "Playwright not installed.") from exc
    except BlockedExternalDependency as exc:
        for cid in case_ids:
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
        return recorder.summarize()

    # Load viewports & checklist so parameters are verified pre-run
    load_and_validate_checklist(viewports_data=load_and_validate_viewports())
    for cid in case_ids:
        recorder.record_case(
            cid,
            "NOT_RUN",
            error="Disposable C1 frontend URL/selectors required for live Playwright execution.",
        )
    return recorder.summarize()
