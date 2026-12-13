# Module 4 — Market-Data Integrity Checker

Governing clause: **C08** | Primary gate: **G03**.

## Purpose

Performs read-only integrity, provenance, freshness, unit conversion, duplicate, and comparable-evidence verification on AGMARKNET-derived snapshots (`data/snapshots/mandi-2026-11-29.jsonl.gz` + `data/snapshots/manifest.json`) without modifying genuine datasets or calling external market APIs.

## Genuine Snapshot Audit Findings (`mandi-2026-11-29.jsonl.gz`)

- **Manifest SHA-256 & row count:** Verified (`5704` rows, `sha256=aa0be123...`).
- **Observed date:** `2026-11-29` across all 5,704 rows (`RECENT` on `2026-11-30`; `HISTORICAL` on `2026-12-12`).
- **Schema & ranges:** 5,704 rows parse cleanly with `min_price <= modal_price <= max_price` and zero duplicate `(commodity, variety, grade, state, district, market, date)` keys.
- **Real upstream anomaly detected:** 4 rows from `Patti APMC, Punjab` (Tomato, Onion, Potato, Green Chilli) carry `0.01` INR/quintal across min/modal/max, which rounds to `0` paise/kg; tracked as `unusable_sub_paisa_rows: 4` (`usable_rows: 5700`), flagged in `range_anomalies` (`rounds_to_zero_paise_per_kg`), and excluded from comparable price medians/ranges.
- **Comparable evidence rules (C08):** Incompatible `(variety, grade)` groups are never merged; duplicate keys are deduplicated before median/range calculation and conflicting duplicate keys are excluded; `min <= modal <= max` is strictly enforced; recent observations (`<= 3d`) allow single comparable local/district observations while historical aggregations (`<= 30d`) require `>= 3` distinct market/date keys without silently falling back to all-India scope.
- **Row-level metadata note:** Individual JSONL rows omit `unit`, `source`, and `retrieved_at` (provenance lives in `manifest.json`; unit follows AGMARKNET `INR_PER_QUINTAL`).

## Commands

```bash
# Inspect genuine snapshot (JSON or human-readable)
python -m verification.market.validator --reference-date 2026-12-12 --human

# Run Module 4 unit tests
python -m unittest discover -s verification/market -p "test_*.py" -v
```
