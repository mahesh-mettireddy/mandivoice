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


def run_readonly_smoke(
    url: str,
    *,
    expected_marker: str = "mandivoice",
) -> dict[str, Any]:
    """Run read-only viewport layout & readiness checks if Playwright is available."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError:
        return {
            "browser_executed": False,
            "status": "BROWSER_AUTOMATION_UNAVAILABLE",
            "reason": "Playwright is not installed in this Python environment.",
        }

    vp_data = load_and_validate_viewports()
    checks: list[dict[str, Any]] = []
    marker_lower = expected_marker.strip().casefold()

    try:
        pw_cm = sync_playwright()
        pw = pw_cm.__enter__()
    except Exception as exc:
        return {
            "browser_executed": False,
            "status": "BROWSER_LAUNCH_FAILED",
            "reason": str(exc),
        }

    try:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as exc:
            return {
                "browser_executed": False,
                "status": "BROWSER_LAUNCH_FAILED",
                "reason": str(exc),
            }

        try:
            for vp in vp_data["viewports"]:
                page = browser.new_page(
                    viewport={"width": vp["width_px"], "height": vp["height_px"]}
                )
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=15000)
                except Exception as exc:
                    page.close()
                    return {
                        "browser_executed": False,
                        "status": "TARGET_UNREACHABLE",
                        "target_url": url,
                        "reason": str(exc),
                    }

                http_status = response.status if response is not None else None
                if http_status is None or http_status < 200 or http_status >= 400:
                    page.close()
                    return {
                        "browser_executed": True,
                        "status": "INVALID_HTTP_RESPONSE",
                        "target_url": url,
                        "http_status": http_status,
                        "reason": f"Unexpected HTTP status {http_status}",
                    }

                metrics = page.evaluate(
                    """() => ({
                        title: document.title || '',
                        bodyTextLen: (document.body && document.body.innerText || '').trim().length,
                        bodySample: (document.body && document.body.innerText || '').slice(0, 500),
                        scrollWidth: document.documentElement.scrollWidth,
                        innerWidth: window.innerWidth,
                        hasMain: Boolean(document.querySelector('main')),
                        hasNav: Boolean(document.querySelector('nav')),
                        lang: document.documentElement.lang || null,
                    })"""
                )
                title_and_body = f"{metrics['title']}\n{metrics['bodySample']}".casefold()
                if marker_lower and marker_lower not in title_and_body:
                    page.close()
                    return {
                        "browser_executed": True,
                        "status": "UNEXPECTED_APPLICATION_PAGE",
                        "target_url": url,
                        "http_status": http_status,
                        "reason": f"Expected page marker {expected_marker!r} not found in title/body",
                    }

                overflow = max(0, int(metrics["scrollWidth"]) - int(metrics["innerWidth"]))
                checks.append(
                    {
                        "viewport_id": vp["viewport_id"],
                        "width_px": vp["width_px"],
                        "http_status": http_status,
                        "horizontal_overflow_px": overflow,
                        "has_main_landmark": bool(metrics["hasMain"]),
                        "has_nav_landmark": bool(metrics["hasNav"]),
                        "html_lang": metrics["lang"],
                        "passed": overflow == 0 and metrics["bodyTextLen"] > 0,
                    }
                )
                page.close()
        finally:
            browser.close()
    finally:
        pw_cm.__exit__(None, None, None)

    failed_vps = sum(1 for c in checks if not c["passed"])
    return {
        "browser_executed": True,
        "status": "LIMITED_SMOKE_PASS" if failed_vps == 0 else "LIMITED_SMOKE_FAIL",
        "target_url": url,
        "total_viewports": len(checks),
        "failed_viewports": failed_vps,
        "checks": checks,
        "note": "Read-only smoke check only; does not establish full 21-check UI acceptance.",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Optional read-only responsive smoke runner for a user-supplied test URL."
    )
    parser.add_argument("--url", required=True, help="Target read-only URL (e.g. http://127.0.0.1:8000)")
    parser.add_argument(
        "--marker",
        default="mandivoice",
        help="Expected case-insensitive application marker in document title/body",
    )
    args = parser.parse_args(argv)
    out = run_readonly_smoke(args.url, expected_marker=args.marker)
    print(json.dumps(out, indent=2))
    if out.get("status") == "LIMITED_SMOKE_PASS":
        return 0
    if out.get("status") == "BROWSER_AUTOMATION_UNAVAILABLE":
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
