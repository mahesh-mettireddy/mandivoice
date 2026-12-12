"""Validators for Module 6 responsive UI checklist, viewports, WCAG contrast, and browser evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REQUIRED_VIEWPORT_WIDTHS = (360, 390, 768, 1024, 1440)
REQUIRED_CHECK_CATEGORIES = (
    "farmer_home",
    "buyer_home",
    "wishu_conversation",
    "listing_creation_review",
    "procurement_recovery_cards",
    "independent_approval_interface",
    "localized_canonical_receipt",
    "account_isolation_and_switch",
    "structured_fallback_voice_unavailable",
    "loading_empty_stale_error_states",
    "navigation",
    "text_overflow",
    "horizontal_page_overflow",
    "touch_targets",
    "keyboard_interaction",
    "visible_focus",
    "readable_contrast",
    "semantic_labels",
    "microphone_permission_feedback",
    "long_localized_text",
    "functional_transitions",
)

# Exact Stitch light-mode design token pairs from mandivoice_design_system.md
STITCH_CONTRAST_PAIRS: tuple[tuple[str, str, str, float], ...] = (
    ("on-bg_on_bg", "#0E1C17", "#F2F5F3", 4.5),
    ("on-surface_on_surface", "#0E1C17", "#FFFFFF", 4.5),
    ("muted_on_surface", "#4F5F58", "#FFFFFF", 4.5),
    ("on-brand_on_brand", "#FFFFFF", "#0B6B4B", 4.5),
    ("on-brand-hover_on_brand-hover", "#FFFFFF", "#08583D", 4.5),
    ("on-sage_on_sage", "#08583D", "#E2F1EA", 4.5),
    ("on-attention-bg_on_attention-bg", "#8A5000", "#FFF4DE", 4.5),
    ("on-error_on_error", "#FFFFFF", "#B42318", 4.5),
    ("on-error-bg_on_error-bg", "#B42318", "#FDECEA", 4.5),
)


class ResponsiveValidationError(ValueError):
    """Raised when viewport config, checklist, or browser evidence fails validation."""


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        raise ResponsiveValidationError(f"Invalid hex color: {hex_color!r}")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def _linear_channel(c8: int) -> float:
    s = c8 / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * _linear_channel(r) + 0.7152 * _linear_channel(g) + 0.0722 * _linear_channel(b)


def wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two hex colors."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter, darker = max(l1, l2), min(l1, l2)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def verify_stitch_palette_contrast() -> dict[str, Any]:
    """Verify all Stitch design-system foreground/background pairs meet >= 4.5:1 AA."""
    results: list[dict[str, Any]] = []
    failures = 0
    for name, fg, bg, min_ratio in STITCH_CONTRAST_PAIRS:
        ratio = wcag_contrast_ratio(fg, bg)
        passed = ratio >= min_ratio
        if not passed:
            failures += 1
        results.append(
            {"pair": name, "fg": fg, "bg": bg, "ratio": ratio, "min_required": min_ratio, "passed": passed}
        )
    return {"total_pairs": len(results), "failures": failures, "pairs": results}


def load_and_validate_viewports(path: Path | None = None) -> dict[str, Any]:
    target = path or (Path(__file__).resolve().parent / "viewports.json")
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ResponsiveValidationError("viewports.json must be a JSON object")
    if data.get("claim_scope") != "TEST_VIEWPORT_PARAMETER_NOT_PHYSICAL_DEVICE":
        raise ResponsiveValidationError(
            "viewports.json must explicitly mark claim_scope as TEST_VIEWPORT_PARAMETER_NOT_PHYSICAL_DEVICE"
        )
    vps = data.get("viewports")
    if not isinstance(vps, list) or not vps:
        raise ResponsiveValidationError("viewports list missing or empty")

    seen_ids: set[str] = set()
    widths: set[int] = set()
    for vp in vps:
        vid = vp.get("viewport_id")
        if not isinstance(vid, str) or not vid.strip() or vid in seen_ids:
            raise ResponsiveValidationError(f"Invalid or duplicate viewport_id: {vid!r}")
        seen_ids.add(vid)
        w = vp.get("width_px")
        h = vp.get("height_px")
        if isinstance(w, bool) or not isinstance(w, int) or w <= 0:
            raise ResponsiveValidationError(f"{vid}: invalid width_px {w!r}")
        if isinstance(h, bool) or not isinstance(h, int) or h <= 0:
            raise ResponsiveValidationError(f"{vid}: invalid height_px {h!r}")
        if vp.get("min_touch_target_px", 0) < 44:
            raise ResponsiveValidationError(f"{vid}: min_touch_target_px must be >= 44")
        if vp.get("min_voice_trigger_px", 0) < 56:
            raise ResponsiveValidationError(f"{vid}: min_voice_trigger_px must be >= 56")
        if vp.get("max_horizontal_overflow_px") != 0:
            raise ResponsiveValidationError(f"{vid}: max_horizontal_overflow_px must be 0")
        widths.add(w)

    missing_widths = [w for w in REQUIRED_VIEWPORT_WIDTHS if w not in widths]
    if missing_widths:
        raise ResponsiveValidationError(f"Missing required viewport widths: {missing_widths}")
    return data


def load_and_validate_checklist(
    path: Path | None = None,
    *,
    viewports_data: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    target = path or (Path(__file__).resolve().parent / "checklist.json")
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ResponsiveValidationError("checklist.json must be a non-empty JSON array")

    vp_data = viewports_data or load_and_validate_viewports()
    valid_vp_ids = {vp["viewport_id"] for vp in vp_data["viewports"]}

    seen_ids: set[str] = set()
    seen_cats: set[str] = set()
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ResponsiveValidationError(f"checklist[{idx}] must be an object")
        cid = item.get("check_id")
        if not isinstance(cid, str) or not cid.strip() or cid in seen_ids:
            raise ResponsiveValidationError(f"Duplicate or invalid check_id: {cid!r}")
        seen_ids.add(cid)

        cat = item.get("category")
        if not isinstance(cat, str) or not cat.strip():
            raise ResponsiveValidationError(f"{cid}: missing category")
        seen_cats.add(cat)

        for req in ("title", "acceptance_condition", "gate", "execution_status"):
            if not isinstance(item.get(req), str) or not item[req].strip():
                raise ResponsiveValidationError(f"{cid}: missing {req!r}")

        if item["execution_status"] not in ("NOT_RUN", "PASS", "FAIL", "BLOCKED"):
            raise ResponsiveValidationError(f"{cid}: invalid execution_status")

        vp_refs = item.get("viewports")
        if not isinstance(vp_refs, list) or not vp_refs:
            raise ResponsiveValidationError(f"{cid}: viewports must be non-empty list")
        for vr in vp_refs:
            if vr not in valid_vp_ids:
                raise ResponsiveValidationError(f"{cid}: unknown viewport_id {vr!r}")

    missing_cats = [c for c in REQUIRED_CHECK_CATEGORIES if c not in seen_cats]
    if missing_cats:
        raise ResponsiveValidationError(
            f"Checklist missing required UI coverage categories: {missing_cats}"
        )
    return raw


def validate_evidence_inventory(
    inventory: Sequence[Mapping[str, Any]],
    *,
    base_dir: Path | None = None,
    verify_files_exist: bool = True,
) -> dict[str, Any]:
    """Validate screenshot/evidence inventory entries and optional SHA-256 checksums."""
    if not isinstance(inventory, Sequence) or isinstance(inventory, (str, bytes)):
        raise ResponsiveValidationError("Evidence inventory must be a list")

    errors: list[str] = []
    verified_count = 0
    for idx, entry in enumerate(inventory):
        if not isinstance(entry, Mapping):
            raise ResponsiveValidationError(f"inventory[{idx}] must be an object")
        cid = entry.get("check_id")
        vid = entry.get("viewport_id")
        rel_path = entry.get("path")
        if not isinstance(cid, str) or not isinstance(vid, str) or not isinstance(rel_path, str):
            errors.append(f"inventory[{idx}]: missing check_id, viewport_id, or path")
            continue
        if verify_files_exist:
            p = (base_dir / rel_path) if base_dir else Path(rel_path)
            if not p.exists():
                errors.append(f"{cid}@{vid}: screenshot file not found at {rel_path}")
                continue
            exp_sha = entry.get("sha256")
            if exp_sha is not None:
                actual_sha = hashlib.sha256(p.read_bytes()).hexdigest()
                if actual_sha != exp_sha:
                    errors.append(f"{cid}@{vid}: sha256 mismatch for {rel_path}")
                    continue
        verified_count += 1

    return {
        "total_items": len(inventory),
        "verified_items": verified_count,
        "valid": not errors,
        "errors": errors,
    }


def evaluate_browser_results(
    raw_results: Mapping[str, Any],
    *,
    checklist: Sequence[Mapping[str, Any]] | None = None,
    viewports_data: Mapping[str, Any] | None = None,
    base_dir: Path | None = None,
    verify_files_exist: bool = True,
) -> dict[str, Any]:
    """Ingest and validate external C1 browser verification results against checklist & thresholds."""
    vp_data = viewports_data or load_and_validate_viewports()
    chk = list(checklist) if checklist is not None else load_and_validate_checklist(viewports_data=vp_data)
    chk_map = {c["check_id"]: c for c in chk}
    vp_map = {v["viewport_id"]: v for v in vp_data["viewports"]}

    if not raw_results.get("browser_executed"):
        raise ResponsiveValidationError(
            "browser_executed must be True to submit browser verification results"
        )
    entries = raw_results.get("results")
    if not isinstance(entries, list):
        raise ResponsiveValidationError("Browser results must contain a 'results' list")

    passed = 0
    failed = 0
    outcomes: list[dict[str, Any]] = []

    for idx, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise ResponsiveValidationError(f"results[{idx}] must be an object")
        cid = str(entry.get("check_id", "")).strip()
        vid = str(entry.get("viewport_id", "")).strip()
        if cid not in chk_map:
            raise ResponsiveValidationError(f"Unknown check_id: {cid!r}")
        if vid not in vp_map:
            raise ResponsiveValidationError(f"Unknown viewport_id: {vid!r}")

        vp_spec = vp_map[vid]
        errors: list[str] = []

        if entry.get("status") not in ("PASS", "FAIL"):
            raise ResponsiveValidationError(f"{cid}@{vid}: invalid status {entry.get('status')!r}")

        overflow = entry.get("horizontal_overflow_px")
        if overflow is not None and overflow > vp_spec["max_horizontal_overflow_px"]:
            errors.append(f"Horizontal overflow {overflow}px > {vp_spec['max_horizontal_overflow_px']}px")

        min_touch = entry.get("min_touch_target_px")
        if min_touch is not None and min_touch < vp_spec["min_touch_target_px"]:
            errors.append(f"Touch target {min_touch}px < {vp_spec['min_touch_target_px']}px")

        voice_px = entry.get("voice_trigger_px")
        if voice_px is not None and voice_px < vp_spec["min_voice_trigger_px"]:
            errors.append(f"Voice trigger {voice_px}px < {vp_spec['min_voice_trigger_px']}px")

        if entry.get("text_clipped") is True:
            errors.append("Text clipping observed")
        if entry.get("keyboard_focus_visible") is False:
            errors.append("Visible keyboard focus missing")
        if entry.get("escape_approves") is True:
            errors.append("CRITICAL: Escape dismissal triggered approval")
        if entry.get("account_switch_leaked") is True:
            errors.append("CRITICAL: Account switch retained previous user cache/state")

        if entry.get("status") == "FAIL":
            errors.append(entry.get("failure_reason") or "Reported FAIL by browser runner")

        ok = not errors
        if ok:
            passed += 1
        else:
            failed += 1
        outcomes.append(
            {
                "check_id": cid,
                "viewport_id": vid,
                "passed": ok,
                "errors": errors,
            }
        )

    inv_report = None
    if "evidence_inventory" in raw_results:
        inv_report = validate_evidence_inventory(
            raw_results["evidence_inventory"],
            base_dir=base_dir,
            verify_files_exist=verify_files_exist,
        )
        if not inv_report["valid"]:
            failed += len(inv_report["errors"])

    return {
        "browser_executed": True,
        "total_checks": len(outcomes),
        "passed_checks": passed,
        "failed_checks": failed,
        "outcomes": outcomes,
        "evidence_inventory": inv_report,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate responsive UI checklist, viewports, Stitch WCAG contrast, or browser results."
    )
    parser.add_argument("--results", type=Path, help="Optional browser results JSON file")
    args = parser.parse_args(argv)

    vp = load_and_validate_viewports()
    chk = load_and_validate_checklist(viewports_data=vp)
    contrast = verify_stitch_palette_contrast()

    if args.results is not None:
        raw = json.loads(args.results.read_text(encoding="utf-8"))
        rep = evaluate_browser_results(raw, checklist=chk, viewports_data=vp, base_dir=args.results.parent)
        print(json.dumps(rep, indent=2))
        return 0 if rep["failed_checks"] == 0 else 1

    print(
        json.dumps(
            {
                "viewports_count": len(vp["viewports"]),
                "checklist_count": len(chk),
                "stitch_palette_contrast": contrast,
                "c1_browser_verification_status": "NOT_RUN",
            },
            indent=2,
        )
    )
    return 0 if contrast["failures"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
