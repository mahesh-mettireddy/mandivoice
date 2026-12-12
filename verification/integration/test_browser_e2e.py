"""Positive & negative contract tests for Two-Role Browser E2E & Accessibility (B6)."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import EXIT_BLOCKED
from verification.responsive.e2e_driver import (
    SelectorMap,
    TwoRoleE2EViolation,
    assert_e2e_fallback_and_security,
    assert_e2e_two_role_journey,
    assert_u01_responsive_multi_profile_and_a11y,
    assert_u02_my_plan_advisory_and_review_dialog,
    assert_u03_orders_committed_receipts_only,
    assert_u04_my_history_search_filter_and_privacy,
    assert_u05_truthful_async_states_no_fixtures,
    run_two_role_browser_suite,
    verify_screenshots_root_confined,
)


class TwoRoleBrowserE2ETests(unittest.TestCase):
    def test_offline_e2e_fails_closed_without_c1_url_or_selectors(self) -> None:
        summary, ec = run_two_role_browser_suite(TargetConfig())
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["overall_status"], "NOT_RUN")
        self.assertEqual(summary["counts"]["not_run"], 8)

        with self.assertRaises(BlockedExternalDependency):
            SelectorMap({"register_form": "#reg"}).validate()

    def test_e2e01_two_role_journey_positive_and_negative_controls(self) -> None:
        assert_e2e_two_role_journey(
            demo_role_switcher_present=False,
            first_approval_offer_state="OPEN",
            counteroffer_invalidated_prior=True,
            agreement_committed=True,
            remaining_goal_qty_kg=200,
            derived_remaining_cap_paise=530_000,
            canonical_readback_present=True,
            receipt_terms_match=True,
        )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_e2e_two_role_journey(
                demo_role_switcher_present=True,  # forbidden bar!
                first_approval_offer_state="OPEN",
                counteroffer_invalidated_prior=True,
                agreement_committed=True,
                remaining_goal_qty_kg=200,
                derived_remaining_cap_paise=530_000,
                canonical_readback_present=True,
                receipt_terms_match=True,
            )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_e2e_two_role_journey(
                demo_role_switcher_present=False,
                first_approval_offer_state="OPEN",
                counteroffer_invalidated_prior=True,
                agreement_committed=True,
                remaining_goal_qty_kg=500,  # didn't decrement after A300
                derived_remaining_cap_paise=530_000,
                canonical_readback_present=True,
                receipt_terms_match=True,
            )

    def test_e2e02_fallback_escape_storage_and_canary_controls(self) -> None:
        assert_e2e_fallback_and_security(
            ai_disabled_flow_completed=True,
            mic_denied_fallback_usable=True,
            tts_absent_text_preserved=True,
            missing_market_publish_succeeded=True,
            storage_keys_after_logout=[],
            escape_key_triggered_approval=False,
            customer_admin_route_denied=True,
            private_budget_canary="14888999",
            rendered_public_text_blobs=["Tomato 300kg @ Rs 25/kg"],
        )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_e2e_fallback_and_security(
                ai_disabled_flow_completed=True,
                mic_denied_fallback_usable=True,
                tts_absent_text_preserved=True,
                missing_market_publish_succeeded=True,
                storage_keys_after_logout=["buyer_draft_cache"],  # leaked on switch!
                escape_key_triggered_approval=False,
                customer_admin_route_denied=True,
                private_budget_canary="14888999",
                rendered_public_text_blobs=[],
            )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_e2e_fallback_and_security(
                ai_disabled_flow_completed=True,
                mic_denied_fallback_usable=True,
                tts_absent_text_preserved=True,
                missing_market_publish_succeeded=True,
                storage_keys_after_logout=[],
                escape_key_triggered_approval=True,  # Escape approved!
                customer_admin_route_denied=True,
                private_budget_canary="14888999",
                rendered_public_text_blobs=[],
            )

    def test_e2e03_root_confined_screenshots_and_sha256_verification(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / "farmer_mobile.png"
            raw = b"fake-png-bytes"
            img.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()

            ok = verify_screenshots_root_confined(
                [
                    {
                        "check_id": "UI_01_FARMER_HOME",
                        "viewport_id": "mobile_small",
                        "status": "PASS",
                        "path": "farmer_mobile.png",
                        "sha256": digest,
                    }
                ],
                evidence_root=root,
            )
            self.assertTrue(ok["evidence_valid"])
            self.assertEqual(ok["passed_checks"], 1)

            bad = verify_screenshots_root_confined(
                [
                    {
                        "check_id": "UI_01_FARMER_HOME",
                        "viewport_id": "mobile_small",
                        "status": "PASS",
                        "path": "../escape.png",
                        "sha256": digest,
                    }
                ],
                evidence_root=root,
            )
            self.assertFalse(bad["evidence_valid"])

    def test_t16_u01_through_u05_frontend_and_ux_contracts(self) -> None:
        assert_u01_responsive_multi_profile_and_a11y(
            tested_widths_px=[360, 390, 768, 1024, 1440],
            tiled_profiles_count=2,
            portrait_and_landscape_verified=True,
            zoom_200_overflow_px=0,
            horizontal_overflow_px=0,
            keyboard_navigation_ok=True,
            focus_visible_ok=True,
            safe_area_ok=True,
            native_scripts_unclipped=True,
            contrast_aa_verified=True,
            min_touch_target_px=44.0,
            primary_mic_target_px=64.0,
            reduced_motion_respected=True,
            customer_routes_with_wishu=True,
            nav_modes_supported=["mobile_central_mic", "desktop_panel", "compact_drawer"],
            design_skill_runtime_deps_added=False,
        )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_u01_responsive_multi_profile_and_a11y(
                tested_widths_px=[360, 390, 768, 1024, 1440],
                tiled_profiles_count=1,  # requires 2 profiles!
                portrait_and_landscape_verified=True,
                zoom_200_overflow_px=0,
                horizontal_overflow_px=0,
                keyboard_navigation_ok=True,
                focus_visible_ok=True,
                safe_area_ok=True,
                native_scripts_unclipped=True,
                contrast_aa_verified=True,
                min_touch_target_px=44.0,
                primary_mic_target_px=64.0,
                reduced_motion_respected=True,
                customer_routes_with_wishu=True,
                nav_modes_supported=["mobile_central_mic", "desktop_panel", "compact_drawer"],
            )

        assert_u02_my_plan_advisory_and_review_dialog(
            plan_payload={"advisory_only": True, "shortfall_kg": 4, "supplier_exclusions": ["SupB"]},
            backend_totals_matched=True,
            stock_reserved=False,
            traditional_checkout_present=False,
            review_dialog_partial_consent_distinct=True,
            review_dialog_manual_fallback_preserved_context=True,
        )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_u02_my_plan_advisory_and_review_dialog(
                plan_payload={"advisory_only": True, "shortfall_kg": 0, "supplier_exclusions": []},
                backend_totals_matched=True,
                stock_reserved=True,
                traditional_checkout_present=False,
                review_dialog_partial_consent_distinct=True,
                review_dialog_manual_fallback_preserved_context=True,
            )

        shared = {"agreement_id": "ag1", "qty_kg": 300, "rate_paise_per_kg": 2500, "total_paise": 750_000, "terms_hash": "h1"}
        assert_u03_orders_committed_receipts_only(
            orders_items=[{"agreement_id": "ag1", "state": "COMMITTED"}],
            buyer_receipt=shared,
            seller_receipt=shared,
            buyer_private_progress_exposed_to_seller=False,
        )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_u03_orders_committed_receipts_only(
                orders_items=[{"offer_id": "off1", "state": "OPEN"}],  # pending offer leaked into Orders!
                buyer_receipt=shared,
                seller_receipt=shared,
                buyer_private_progress_exposed_to_seller=False,
            )

        assert_u04_my_history_search_filter_and_privacy(
            filters_available=["All", "Conversations", "Offers", "Decisions", "Agreements"],
            search_supported=True,
            pagination_supported=True,
            retention_controls_present=True,
            original_and_corrected_distinct=True,
            cross_role_or_private_budget_leaked=False,
        )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_u04_my_history_search_filter_and_privacy(
                filters_available=["All"],
                search_supported=True,
                pagination_supported=True,
                retention_controls_present=True,
                original_and_corrected_distinct=True,
                cross_role_or_private_budget_leaked=False,
            )

        assert_u05_truthful_async_states_no_fixtures(
            observed_states=["loading", "empty", "stale", "expired", "failed", "cancelled", "pending", "unknown", "committed"],
            fixture_bar_present=False,
            pin_1234_shortcut_present=False,
            canned_voice_replies_present=False,
        )
        with self.assertRaises(TwoRoleE2EViolation):
            assert_u05_truthful_async_states_no_fixtures(
                observed_states=["loading", "empty", "stale", "expired", "failed", "cancelled", "pending", "unknown", "committed"],
                fixture_bar_present=True,
                pin_1234_shortcut_present=False,
                canned_voice_replies_present=False,
            )


if __name__ == "__main__":
    unittest.main()
