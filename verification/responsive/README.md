# Module 6 — Responsive UI and Accessibility Verification

Governing contract: **B12**, **C12**, **C13**, **C15**, **Gate 10**, and the approved **Stitch UI/UX Design System** (`mandivoice_design_system.md`).

## Contents

- `viewports.json`: Five representative viewport test parameters (`360x800`, `390x844`, `768x1024`, `1024x768`, `1440x900`) explicitly tagged as test viewport parameters rather than physical device claims.
- `checklist.json`: 21 structured UI & accessibility checks covering Farmer/Buyer homes, Wishu drawer/conversation, listing review, procurement recovery, independent ReviewDialog, canonical receipt, account switch cache purge, structured fallback without voice/AI, loading/empty/stale/error states, navigation, text & horizontal overflow, `>=44px` / `>=56px` touch targets, keyboard & focus, WCAG AA contrast, semantic labels, mic permission feedback, long Hindi/Telugu native script, and restrained `prefers-reduced-motion` transitions.
- `validator.py`: Validates viewports, checklist coverage, Stitch palette WCAG 2.1 AA contrast ratios, browser execution results, and screenshot/evidence inventories.
- `smoke_runner.py`: Optional generic read-only Playwright smoke runner for a user-supplied URL (runs only if Playwright is already available in the Python environment; never modifies packages or invents C1 routes/selectors). Exit codes: `0` = `LIMITED_SMOKE_PASS`, `2` = `BROWSER_AUTOMATION_UNAVAILABLE`, `1` = browser launch failed, target unreachable, invalid HTTP status, unexpected page, or layout smoke failure.

## Evidence Security & Coverage Rules

- Every `(check_id, viewport_id)` combination must be unique and valid for that checklist item.
- Measured fields are mandatory for PASS (`horizontal_overflow_px`, `min_touch_target_px >= 44`, `voice_trigger_px >= 56`, `text_clipped`, `keyboard_focus_visible`, `escape_approves=false`, `account_switch_leaked=false`, `contrast_ratio >= 4.5` evaluated at full floating precision).
- Evidence screenshot paths are strictly confined inside the designated evidence directory (`base_dir`) with symlinks, `..` traversals, directories, and missing SHA-256 checksums rejected. Evidence errors are tracked separately from `failed_checks`.

## C1 Browser Adapter Boundary

Once the C1 frontend is built, a Playwright/E2E adapter maps C1 UI selectors against `checklist.json` and emits a JSON payload for `validator.py --results <results.json>` containing `browser_executed: true`, per-check measurements (`horizontal_overflow_px`, `min_touch_target_px`, `voice_trigger_px`, `text_clipped`, `keyboard_focus_visible`, `escape_approves`, `account_switch_leaked`), and `evidence_inventory`.

Until executed against the integrated C1 application, C1 browser verification remains **`NOT RUN`**.

## Commands

```bash
# Validate viewports, checklist, and Stitch WCAG contrast
python -m verification.responsive.validator

# Validate external browser run results
python -m verification.responsive.validator --results path/to/browser_results.json

# Run Module 6 unit tests
python -m unittest discover -s verification/responsive -p "test_*.py" -v
```
