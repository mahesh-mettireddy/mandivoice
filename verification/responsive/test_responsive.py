"""Automated tests for Module 6 responsive UI and accessibility verification assets."""

from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from verification.responsive import (
    REQUIRED_CHECK_CATEGORIES,
    REQUIRED_VIEWPORT_WIDTHS,
    ResponsiveValidationError,
    evaluate_browser_results,
    load_and_validate_checklist,
    load_and_validate_viewports,
    validate_evidence_inventory,
    verify_stitch_palette_contrast,
    wcag_contrast_ratio,
)
from verification.responsive.smoke_runner import run_readonly_smoke


class TestResponsiveAssetsAndContrast(unittest.TestCase):
    def test_viewports_and_checklist_cover_all_required_dimensions_and_categories(self) -> None:
        vp_data = load_and_validate_viewports()
        self.assertEqual(vp_data["claim_scope"], "TEST_VIEWPORT_PARAMETER_NOT_PHYSICAL_DEVICE")
        widths = {v["width_px"] for v in vp_data["viewports"]}
        for w in REQUIRED_VIEWPORT_WIDTHS:
            self.assertIn(w, widths)

        chk = load_and_validate_checklist(viewports_data=vp_data)
        self.assertEqual(len(chk), 21)
        cats = {c["category"] for c in chk}
        for req in REQUIRED_CHECK_CATEGORIES:
            self.assertIn(req, cats)
        for item in chk:
            self.assertEqual(item["execution_status"], "NOT_RUN")

    def test_stitch_palette_meets_wcag_aa_contrast(self) -> None:
        res = verify_stitch_palette_contrast()
        self.assertEqual(res["failures"], 0)
        self.assertGreaterEqual(wcag_contrast_ratio("#FFFFFF", "#0B6B4B"), 4.5)
        self.assertGreaterEqual(wcag_contrast_ratio("#0E1C17", "#F2F5F3"), 4.5)

    def test_rejects_bad_checklist_and_bad_browser_results(self) -> None:
        chk = load_and_validate_checklist()
        with tempfile.TemporaryDirectory() as td:
            bad_vp_path = Path(td) / "vp.json"
            vp = load_and_validate_viewports()
            vp_bad = copy.deepcopy(vp)
            vp_bad["claim_scope"] = "VERIFIED_ON_REAL_IPHONE"
            bad_vp_path.write_text(__import__("json").dumps(vp_bad), encoding="utf-8")
            with self.assertRaises(ResponsiveValidationError):
                load_and_validate_viewports(bad_vp_path)

        # Cannot submit browser results claiming browser_executed=False
        with self.assertRaises(ResponsiveValidationError):
            evaluate_browser_results({"browser_executed": False, "results": []}, checklist=chk)

        # Negative checks caught: overflow > 0, touch target < 44, voice trigger < 56, escape_approves
        bad_browser = {
            "browser_executed": True,
            "results": [
                {
                    "check_id": "UI_13_HORIZONTAL_OVERFLOW",
                    "viewport_id": "mobile_small",
                    "status": "PASS",
                    "horizontal_overflow_px": 18,
                },
                {
                    "check_id": "UI_14_TOUCH_TARGETS",
                    "viewport_id": "mobile_small",
                    "status": "PASS",
                    "min_touch_target_px": 32,
                    "voice_trigger_px": 48,
                },
                {
                    "check_id": "UI_06_APPROVAL_INTERFACE",
                    "viewport_id": "desktop_wide",
                    "status": "PASS",
                    "escape_approves": True,
                },
            ],
        }
        rep = evaluate_browser_results(bad_browser, checklist=chk)
        self.assertEqual(rep["passed_checks"], 0)
        self.assertEqual(rep["failed_checks"], 3)

    def test_positive_browser_results_and_evidence_inventory(self) -> None:
        chk = load_and_validate_checklist()
        with tempfile.TemporaryDirectory() as td:
            shot = Path(td) / "farmer_360.png"
            shot.write_bytes(b"fake-png-bytes-for-hash-check")
            import hashlib

            sha = hashlib.sha256(shot.read_bytes()).hexdigest()
            payload = {
                "browser_executed": True,
                "results": [
                    {
                        "check_id": "UI_01_FARMER_HOME",
                        "viewport_id": "mobile_small",
                        "status": "PASS",
                        "horizontal_overflow_px": 0,
                        "min_touch_target_px": 44,
                        "voice_trigger_px": 56,
                        "text_clipped": False,
                        "keyboard_focus_visible": True,
                    }
                ],
                "evidence_inventory": [
                    {
                        "check_id": "UI_01_FARMER_HOME",
                        "viewport_id": "mobile_small",
                        "path": "farmer_360.png",
                        "sha256": sha,
                    }
                ],
            }
            rep = evaluate_browser_results(payload, checklist=chk, base_dir=Path(td))
            self.assertEqual(rep["passed_checks"], 1)
            self.assertEqual(rep["failed_checks"], 0)
            self.assertTrue(rep["evidence_inventory"]["valid"])

            # Missing screenshot file fails inventory validation
            missing_inv = validate_evidence_inventory(
                [{"check_id": "UI_01_FARMER_HOME", "viewport_id": "mobile_small", "path": "missing.png"}],
                base_dir=Path(td),
                verify_files_exist=True,
            )
            self.assertFalse(missing_inv["valid"])

    def test_smoke_runner_reports_gracefully_when_playwright_absent_or_url_unreachable(self) -> None:
        import sys
        from unittest.mock import patch

        # Simulated missing playwright dependency
        with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            res = run_readonly_smoke("http://127.0.0.1:8000")
            self.assertFalse(res["browser_executed"])
            self.assertEqual(res["status"], "BROWSER_AUTOMATION_UNAVAILABLE")

        # Unreachable URL when playwright is available returns structured non-crashing status
        res_unreach = run_readonly_smoke("http://127.0.0.1:59999")
        self.assertFalse(res_unreach["browser_executed"])
        self.assertIn(
            res_unreach["status"],
            ("BROWSER_AUTOMATION_UNAVAILABLE", "TARGET_UNREACHABLE_OR_BROWSER_ERROR"),
        )


if __name__ == "__main__":
    unittest.main()
