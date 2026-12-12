"""Two-role isolated Playwright E2E driver & assertions (G01-G10, B12, C12, C13, C15)."""

from __future__ import annotations

import hashlib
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


def run_two_role_browser_suite(
    config: TargetConfig,
    *,
    selector_map: SelectorMap | None = None,
) -> tuple[dict[str, Any], int]:
    case_ids = ("OBL_E2E_01", "OBL_E2E_02", "OBL_E2E_03")
    recorder = SuiteRunRecorder(
        suite_name="c1_browser_e2e",
        scope="C1_BROWSER_E2E",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=case_ids,
    )
    try:
        config.require_mutation_allowed()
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
