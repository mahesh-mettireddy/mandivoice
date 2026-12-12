"""Optional generic read-only browser smoke runner for a user-supplied URL.

Never installs browser packages, never modifies application files, never invents
C1-specific routes or selectors, and never performs consequential mutations.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Sequence

from verification.responsive.validator import load_and_validate_viewports


def run_readonly_smoke(url: str) -> dict[str, Any]:
    """Run read-only viewport layout & semantic landmark smoke checks if Playwright is available."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError:
        return {
            "browser_executed": False,
            "status": "BROWSER_AUTOMATION_UNAVAILABLE",
            "reason": "Playwright is not installed in this Python environment; skipping live browser run without modifying dependencies.",
        }

    vp_data = load_and_validate_viewports()
    checks: list[dict[str, Any]] = []

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                for vp in vp_data["viewports"]:
                    page = browser.new_page(
                        viewport={"width": vp["width_px"], "height": vp["height_px"]}
                    )
                    page.goto(url, wait_until="domcontentloaded", timeout=15000)
                    metrics = page.evaluate(
                        """() => ({
                            scrollWidth: document.documentElement.scrollWidth,
                            innerWidth: window.innerWidth,
                            hasMain: Boolean(document.querySelector('main')),
                            hasNav: Boolean(document.querySelector('nav')),
                            lang: document.documentElement.lang || null,
                        })"""
                    )
                    overflow = max(0, int(metrics["scrollWidth"]) - int(metrics["innerWidth"]))
                    checks.append(
                        {
                            "viewport_id": vp["viewport_id"],
                            "width_px": vp["width_px"],
                            "horizontal_overflow_px": overflow,
                            "has_main_landmark": bool(metrics["hasMain"]),
                            "has_nav_landmark": bool(metrics["hasNav"]),
                            "html_lang": metrics["lang"],
                            "passed": overflow == 0,
                        }
                    )
                    page.close()
            finally:
                browser.close()
    except Exception as exc:
        return {
            "browser_executed": False,
            "status": "TARGET_UNREACHABLE_OR_BROWSER_ERROR",
            "target_url": url,
            "reason": str(exc),
        }

    return {
        "browser_executed": True,
        "target_url": url,
        "total_viewports": len(checks),
        "failed_viewports": sum(1 for c in checks if not c["passed"]),
        "checks": checks,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Optional read-only responsive smoke runner for a user-supplied test URL."
    )
    parser.add_argument("--url", required=True, help="Target read-only URL (e.g. http://127.0.0.1:8000)")
    args = parser.parse_args(argv)
    out = run_readonly_smoke(args.url)
    print(json.dumps(out, indent=2))
    if not out.get("browser_executed"):
        return 0
    return 0 if out.get("failed_viewports", 1) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
