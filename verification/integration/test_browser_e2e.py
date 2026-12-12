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
    run_two_role_browser_suite,
    verify_screenshots_root_confined,
)


class TwoRoleBrowserE2ETests(unittest.TestCase):
    def test_offline_e2e_fails_closed_without_c1_url_or_selectors(self) -> None:
        summary, ec = run_two_role_browser_suite(TargetConfig())
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["overall_status"], "NOT_RUN")
        self.assertEqual(summary["counts"]["not_run"], 3)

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


if __name__ == "__main__":
    unittest.main()
