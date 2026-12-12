"""Module 6 — Responsive UI & Accessibility Verification (G10, C12, C13, C15, Stitch UI/UX)."""

from verification.responsive.validator import (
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

__all__ = [
    "REQUIRED_CHECK_CATEGORIES",
    "REQUIRED_VIEWPORT_WIDTHS",
    "ResponsiveValidationError",
    "evaluate_browser_results",
    "load_and_validate_checklist",
    "load_and_validate_viewports",
    "validate_evidence_inventory",
    "verify_stitch_palette_contrast",
    "wcag_contrast_ratio",
    "wcag_contrast_ratio_exact",
]
