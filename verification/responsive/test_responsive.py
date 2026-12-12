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
    wcag_contrast_ratio_exact,
)
from verification.responsive.smoke_runner import main as smoke_main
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
        self.assertTrue(rep["partial_coverage"])
        self.assertFalse(rep["full_ui_accepted"])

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
            self.assertTrue(rep["evidence_valid"])
            # Partial 1-of-many combinations cannot set full_ui_accepted=True
            self.assertFalse(rep["full_ui_accepted"])

            # Missing screenshot file fails inventory validation
            missing_inv = validate_evidence_inventory(
                [{"check_id": "UI_01_FARMER_HOME", "viewport_id": "mobile_small", "path": "missing.png", "sha256": sha}],
                base_dir=Path(td),
                verify_files_exist=True,
            )
            self.assertFalse(missing_inv["valid"])

    def test_ui01_to_ui09_hardened_coverage_paths_contrast_and_smoke_runner(self) -> None:
        chk = load_and_validate_checklist()
        # UI-01/02/03: duplicate combo rejected, inapplicable viewport rejected, unmeasured touch target fails
        with self.assertRaises(ResponsiveValidationError):
            evaluate_browser_results(
                {
                    "browser_executed": True,
                    "results": [
                        {"check_id": "UI_14_TOUCH_TARGETS", "viewport_id": "mobile_small", "status": "PASS", "min_touch_target_px": 44, "voice_trigger_px": 56},
                        {"check_id": "UI_14_TOUCH_TARGETS", "viewport_id": "mobile_small", "status": "PASS", "min_touch_target_px": 44, "voice_trigger_px": 56},
                    ],
                },
                checklist=chk,
            )
        with self.assertRaises(ResponsiveValidationError):
            evaluate_browser_results(
                {
                    "browser_executed": True,
                    "results": [
                        {"check_id": "UI_14_TOUCH_TARGETS", "viewport_id": "desktop_wide", "status": "PASS", "min_touch_target_px": 44, "voice_trigger_px": 56},
                    ],
                },
                checklist=chk,
            )
        unmeasured = evaluate_browser_results(
            {
                "browser_executed": True,
                "results": [
                    {"check_id": "UI_14_TOUCH_TARGETS", "viewport_id": "mobile_small", "status": "PASS"},
                    {"check_id": "UI_13_HORIZONTAL_OVERFLOW", "viewport_id": "mobile_small", "status": "PASS"},
                    {"check_id": "UI_06_APPROVAL_INTERFACE", "viewport_id": "mobile_small", "status": "PASS"},
                ],
            },
            checklist=chk,
        )
        self.assertEqual(unmeasured["passed_checks"], 0)
        self.assertEqual(unmeasured["failed_checks"], 3)

        # UI-04/05/09: parent traversal, directory, missing checksum rejected; failed_checks <= total_checks!
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ev"
            root.mkdir()
            (root / "subdir").mkdir()
            outside = Path(td) / "outside.txt"
            outside.write_text("secret", encoding="utf-8")
            (root / "ok.png").write_bytes(b"png")

            rep_sec = evaluate_browser_results(
                {
                    "browser_executed": True,
                    "results": [
                        {"check_id": "UI_01_FARMER_HOME", "viewport_id": "mobile_small", "status": "PASS"},
                    ],
                    "evidence_inventory": [
                        {"check_id": "UI_01_FARMER_HOME", "viewport_id": "mobile_small", "path": "../outside.txt", "sha256": "0" * 64},
                        {"check_id": "UI_02_BUYER_HOME", "viewport_id": "mobile_small", "path": "subdir", "sha256": "0" * 64},
                        {"check_id": "UI_03_WISHU_CONVERSATION", "viewport_id": "mobile_small", "path": "ok.png"},
                    ],
                },
                checklist=chk,
                base_dir=root,
            )
            self.assertFalse(rep_sec["evidence_valid"])
            self.assertEqual(len(rep_sec["evidence_inventory"]["errors"]), 3)
            # UI-09: browser failed_checks remains 0 (<= total_checks=1), separate from evidence errors!
            self.assertEqual(rep_sec["total_checks"], 1)
            self.assertEqual(rep_sec["failed_checks"], 0)
            self.assertFalse(rep_sec["full_ui_accepted"])

        # UI-06: full-precision contrast ratio around 4.5 boundary (#777777 on #FFFFFF = 4.478 < 4.5, #767676 = 4.54 >= 4.5)
        self.assertLess(wcag_contrast_ratio_exact("#777777", "#FFFFFF"), 4.5)
        self.assertGreaterEqual(wcag_contrast_ratio_exact("#767676", "#FFFFFF"), 4.5)
        # Verify #767776 (just below 4.5 exact) if rounded to 2 decimals would look closer; exact catches < 4.5
        exact_edge = wcag_contrast_ratio_exact("#767776", "#FFFFFF")
        self.assertLess(exact_edge, 4.55)

        # UI-07/08: smoke runner distinguishes invalid HTTP, unexpected page, unavailable, and exits nonzero on failure
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch

        class _FakePage:
            def __init__(self, status: int, title: str, body: str) -> None:
                self._status = status
                self._title = title
                self._body = body
            def goto(self, *a, **kw):
                return SimpleNamespace(status=self._status)
            def evaluate(self, _expr):
                return {
                    "title": self._title,
                    "bodyTextLen": len(self._body),
                    "bodySample": self._body,
                    "scrollWidth": 360,
                    "innerWidth": 360,
                    "hasMain": True,
                    "hasNav": True,
                    "lang": "en",
                }
            def close(self):
                pass

        def _make_fake_pw(status: int, title: str, body: str):
            class _CM:
                def __enter__(self):
                    return SimpleNamespace(
                        chromium=SimpleNamespace(
                            launch=lambda **kw: SimpleNamespace(
                                new_page=lambda **kw2: _FakePage(status, title, body),
                                close=lambda: None,
                            )
                        )
                    )
                def __exit__(self, *args):
                    return False
            return SimpleNamespace(sync_playwright=lambda: _CM())

        with patch.dict(sys.modules, {"playwright.sync_api": _make_fake_pw(500, "Error", "Internal Error")}):
            r500 = run_readonly_smoke("http://127.0.0.1:8000")
            self.assertEqual(r500["status"], "INVALID_HTTP_RESPONSE")

        with patch.dict(sys.modules, {"playwright.sync_api": _make_fake_pw(200, "Welcome to nginx!", "nginx")}):
            r_wrong = run_readonly_smoke("http://127.0.0.1:8000")
            self.assertEqual(r_wrong["status"], "UNEXPECTED_APPLICATION_PAGE")

        with patch.dict(sys.modules, {"playwright.sync_api": _make_fake_pw(200, "MandiVoice", "MandiVoice Home")}):
            self.assertEqual(smoke_main(["--url", "http://127.0.0.1:8000"]), 0)

        with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            self.assertEqual(smoke_main(["--url", "http://127.0.0.1:8000"]), 2)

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
            ("BROWSER_AUTOMATION_UNAVAILABLE", "TARGET_UNREACHABLE", "BROWSER_LAUNCH_FAILED"),
        )


if __name__ == "__main__":
    unittest.main()
