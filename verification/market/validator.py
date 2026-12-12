"""Market-data schema, provenance, freshness, Decimal unit, and coverage validator (C08/G03)."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum
from pathlib import Path
from statistics import median
from typing import Any, Mapping, Sequence

from verification.market.reader import SnapshotData, load_snapshot

DEFAULT_RECENT_DAYS = 3
DEFAULT_HISTORICAL_DAYS = 30
DEFAULT_MIN_COMPARABLE_OBSERVATIONS = 3
MAX_MARKET_RAW_DECIMAL = Decimal("1000000000000")


class FreshnessStatus(str, Enum):
    RECENT = "RECENT"
    HISTORICAL = "HISTORICAL"
    STALE = "STALE"
    FUTURE_DATED = "FUTURE_DATED"
    MISSING_DATE = "MISSING_DATE"


@dataclass(frozen=True)
class MarketIntegrityReport:
    snapshot_file: str
    reference_date: str
    schema_validity: dict[str, Any]
    source_provenance: dict[str, Any]
    data_freshness: dict[str, Any]
    duplicates: dict[str, Any]
    range_anomalies: tuple[dict[str, Any], ...]
    missing_metadata_counts: dict[str, int]
    unit_conversion_checks: dict[str, Any]
    limitations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_file": self.snapshot_file,
            "reference_date": self.reference_date,
            "schema_validity": self.schema_validity,
            "source_provenance": self.source_provenance,
            "data_freshness": self.data_freshness,
            "duplicates": self.duplicates,
            "range_anomalies": list(self.range_anomalies),
            "missing_metadata_counts": self.missing_metadata_counts,
            "unit_conversion_checks": self.unit_conversion_checks,
            "limitations": list(self.limitations),
        }


def _to_decimal(val: Any) -> Decimal | None:
    if isinstance(val, bool) or val is None:
        return None
    dec: Decimal | None = None
    if isinstance(val, Decimal):
        dec = val
    elif isinstance(val, int):
        dec = Decimal(val)
    elif isinstance(val, float):
        try:
            dec = Decimal(str(val))
        except InvalidOperation:
            return None
    elif isinstance(val, str) and val.strip():
        try:
            dec = Decimal(val.strip())
        except InvalidOperation:
            return None
    if dec is None or not dec.is_finite():
        return None
    return dec


def convert_price_to_paise_per_kg(raw_price: Any, unit: str = "INR_PER_QUINTAL") -> int:
    """Exact Decimal conversion to integer paise/kg using ROUND_HALF_UP per C03."""
    dec = _to_decimal(raw_price)
    if dec is None or not dec.is_finite() or dec < 0 or dec > MAX_MARKET_RAW_DECIMAL:
        raise ValueError(f"Invalid or out-of-bounds nonnegative numeric price: {raw_price!r}")

    if unit == "INR_PER_QUINTAL":
        paise_per_kg = dec
    elif unit == "INR_PER_KG":
        paise_per_kg = dec * Decimal(100)
    elif unit == "PAISE_PER_KG":
        paise_per_kg = dec
    else:
        raise ValueError(f"Unsupported market price unit: {unit!r}")

    if paise_per_kg > MAX_MARKET_RAW_DECIMAL:
        raise ValueError(f"Converted price exceeds technical bound: {paise_per_kg}")
    rounded = paise_per_kg.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(rounded)


def _parse_iso_date(raw: Any) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def classify_freshness(
    observed_date: date | None,
    reference_date: date,
    *,
    recent_days: int = DEFAULT_RECENT_DAYS,
    historical_days: int = DEFAULT_HISTORICAL_DAYS,
) -> FreshnessStatus:
    """Classify observation freshness per C08; stale genuine data is NOT corrupt."""
    if observed_date is None:
        return FreshnessStatus.MISSING_DATE
    age_days = (reference_date - observed_date).days
    if age_days < 0:
        return FreshnessStatus.FUTURE_DATED
    if age_days <= recent_days:
        return FreshnessStatus.RECENT
    if age_days <= historical_days:
        return FreshnessStatus.HISTORICAL
    return FreshnessStatus.STALE


def validate_snapshot_integrity(
    snapshot: SnapshotData,
    *,
    reference_date: date,
    recent_days: int = DEFAULT_RECENT_DAYS,
    historical_days: int = DEFAULT_HISTORICAL_DAYS,
    default_unit: str = "INR_PER_QUINTAL",
) -> MarketIntegrityReport:
    """Validate snapshot schema, provenance, freshness, duplicates, ranges, and unit math."""
    total_rows = len(snapshot.rows)
    valid_schema_rows = 0
    usable_rows = 0
    unusable_sub_paisa_rows = 0
    invalid_schema_rows: list[dict[str, Any]] = []
    missing_meta = Counter(
        {
            "commodity": 0,
            "variety": 0,
            "grade": 0,
            "state": 0,
            "district": 0,
            "market": 0,
            "date": 0,
            "unit": 0,
            "source_row_field": 0,
            "retrieved_at_row_field": 0,
        }
    )
    freshness_counts = Counter({s.value: 0 for s in FreshnessStatus})
    range_anomalies: list[dict[str, Any]] = []
    seen_keys: dict[tuple[str, ...], list[tuple[int, Decimal, Decimal, Decimal]]] = {}
    unit_samples = 0
    unit_failures = 0
    commodities_seen: Counter[str] = Counter()
    dates_seen: list[date] = []

    for idx, row in enumerate(snapshot.rows):
        if not isinstance(row, Mapping):
            invalid_schema_rows.append({"row_index": idx, "errors": ["row_not_an_object"]})
            continue

        row_errors: list[str] = []
        row_usable = True

        for meta_key in ("commodity", "variety", "grade", "state", "district", "market", "date"):
            val = row.get(meta_key)
            if val is None or (isinstance(val, str) and not val.strip()):
                missing_meta[meta_key] += 1
                if meta_key in ("commodity", "market", "date"):
                    row_errors.append(f"missing_required_{meta_key}")
            elif not isinstance(val, str):
                row_errors.append(f"invalid_type_{meta_key}")

        if "unit" not in row or not row.get("unit"):
            missing_meta["unit"] += 1
        elif not isinstance(row.get("unit"), str):
            row_errors.append("invalid_type_unit")
        if "source" not in row or not row.get("source"):
            missing_meta["source_row_field"] += 1
        if "retrieved_at" not in row or not row.get("retrieved_at"):
            missing_meta["retrieved_at_row_field"] += 1

        raw_date = row.get("date")
        obs_date = _parse_iso_date(raw_date)
        if isinstance(raw_date, str) and raw_date.strip() and obs_date is None:
            row_errors.append("invalid_date_format")
        if obs_date is not None:
            dates_seen.append(obs_date)
        freshness_counts[
            classify_freshness(
                obs_date,
                reference_date,
                recent_days=recent_days,
                historical_days=historical_days,
            ).value
        ] += 1

        min_d = _to_decimal(row.get("min_price"))
        max_d = _to_decimal(row.get("max_price"))
        mod_d = _to_decimal(row.get("modal_price"))
        if min_d is None or max_d is None or mod_d is None:
            row_errors.append("missing_or_non_finite_price")
            row_usable = False
        else:
            if min_d <= 0 or max_d <= 0 or mod_d <= 0:
                row_errors.append("non_positive_price")
                row_usable = False
                range_anomalies.append(
                    {"row_index": idx, "reason": "non_positive_price", "market": row.get("market"), "date": row.get("date")}
                )
            elif min_d > max_d or mod_d < min_d or mod_d > max_d:
                row_errors.append("inconsistent_price_range")
                row_usable = False
                range_anomalies.append(
                    {
                        "row_index": idx,
                        "reason": "inconsistent_price_range",
                        "min": str(min_d),
                        "modal": str(mod_d),
                        "max": str(max_d),
                        "market": row.get("market"),
                        "date": row.get("date"),
                    }
                )
            row_unit = str(row.get("unit") or default_unit)
            try:
                min_p = convert_price_to_paise_per_kg(min_d, row_unit)
                mod_p = convert_price_to_paise_per_kg(mod_d, row_unit)
                max_p = convert_price_to_paise_per_kg(max_d, row_unit)
                unit_samples += 1
                if min_p <= 0 or mod_p <= 0 or max_p <= 0:
                    row_usable = False
                    unusable_sub_paisa_rows += 1
                    range_anomalies.append(
                        {
                            "row_index": idx,
                            "reason": "rounds_to_zero_paise_per_kg",
                            "min": str(min_d),
                            "modal": str(mod_d),
                            "max": str(max_d),
                            "market": row.get("market"),
                            "date": row.get("date"),
                        }
                    )
            except ValueError:
                unit_failures += 1
                row_usable = False
                row_errors.append("unit_conversion_failed")

        if isinstance(row.get("commodity"), str) and row["commodity"].strip():
            commodities_seen[row["commodity"].strip()] += 1

        if min_d is not None and max_d is not None and mod_d is not None:
            key = (
                str(row.get("commodity") or "").strip().casefold(),
                str(row.get("variety") or "").strip().casefold(),
                str(row.get("grade") or "").strip().casefold(),
                str(row.get("state") or "").strip().casefold(),
                str(row.get("district") or "").strip().casefold(),
                str(row.get("market") or "").strip().casefold(),
                str(row.get("date") or "").strip(),
            )
            seen_keys.setdefault(key, []).append((idx, min_d, mod_d, max_d))

        if row_errors:
            invalid_schema_rows.append({"row_index": idx, "errors": row_errors})
        else:
            valid_schema_rows += 1
            if row_usable:
                usable_rows += 1

    exact_duplicate_groups = 0
    conflicting_duplicate_groups = 0
    duplicate_extra_rows = 0
    for entries in seen_keys.values():
        if len(entries) > 1:
            duplicate_extra_rows += len(entries) - 1
            prices_set = {(e[1], e[2], e[3]) for e in entries}
            if len(prices_set) == 1:
                exact_duplicate_groups += 1
            else:
                conflicting_duplicate_groups += 1

    m = snapshot.manifest
    manifest_has_provenance = bool(
        m and m.source and m.licence and m.source_version and m.retrieved_at
    )
    provenance_notes: list[str] = []
    if not m:
        provenance_notes.append("Manifest file missing; source, licence, and retrieval date unknown.")
    else:
        if not m.retrieved_at:
            provenance_notes.append("Manifest missing retrieved_at timestamp (not fabricated).")
        if not m.source_version:
            provenance_notes.append("Manifest missing source_version.")
        if snapshot.sha256_verified is False:
            provenance_notes.append("Declared manifest SHA-256 does NOT match file bytes.")
        if snapshot.row_count_verified is False:
            provenance_notes.append("Declared manifest row count does NOT match parsed rows.")
    provenance_notes.append(
        "Structural validity and declared source labels do not independently authenticate upstream origin."
    )

    limitations = [
        "Offline snapshot audit only; live AGMARKNET/api.dharun.dev network calls were NOT executed.",
        "AGMARKNET observations are wholesale mandi prices (INR/quintal), never retail or farmgate prices.",
    ]
    if missing_meta["unit"] == total_rows and total_rows > 0:
        limitations.append(
            f"Individual JSONL rows omit an explicit 'unit' field; assumed {default_unit} per AGMARKNET convention."
        )

    return MarketIntegrityReport(
        snapshot_file=snapshot.snapshot_path.name,
        reference_date=reference_date.isoformat(),
        schema_validity={
            "total_rows": total_rows,
            "valid_rows": valid_schema_rows,
            "usable_rows": usable_rows,
            "unusable_sub_paisa_rows": unusable_sub_paisa_rows,
            "invalid_rows": len(invalid_schema_rows),
            "invalid_samples": invalid_schema_rows[:10],
            "distinct_commodities": dict(commodities_seen),
            "observed_date_min": min(dates_seen).isoformat() if dates_seen else None,
            "observed_date_max": max(dates_seen).isoformat() if dates_seen else None,
        },
        source_provenance={
            "manifest_present": m is not None,
            "sha256_actual": snapshot.actual_sha256,
            "sha256_verified": snapshot.sha256_verified,
            "row_count_verified": snapshot.row_count_verified,
            "source": m.source if m else None,
            "licence": m.licence if m else None,
            "source_version": m.source_version if m else None,
            "retrieved_at": m.retrieved_at if m else None,
            "manifest_provenance_complete": manifest_has_provenance,
            "independently_authenticated": False,
            "notes": provenance_notes,
        },
        data_freshness={
            "recent_policy_days": recent_days,
            "historical_policy_days": historical_days,
            "counts": dict(freshness_counts),
        },
        duplicates={
            "distinct_keys": len(seen_keys),
            "exact_duplicate_groups": exact_duplicate_groups,
            "conflicting_duplicate_groups": conflicting_duplicate_groups,
            "duplicate_extra_rows": duplicate_extra_rows,
        },
        range_anomalies=tuple(range_anomalies[:25]),
        missing_metadata_counts=dict(missing_meta),
        unit_conversion_checks={
            "default_unit": default_unit,
            "converted_samples": unit_samples,
            "conversion_failures": unit_failures,
        },
        limitations=tuple(limitations),
    )


def evaluate_comparable_evidence(
    rows: Sequence[Mapping[str, Any]],
    *,
    commodity: str,
    reference_date: date,
    variety: str | None = None,
    grade: str | None = None,
    market: str | None = None,
    district: str | None = None,
    state: str | None = None,
    allow_national_fallback: bool = False,
    recent_days: int = DEFAULT_RECENT_DAYS,
    historical_days: int = DEFAULT_HISTORICAL_DAYS,
    min_recent_observations: int = 1,
    min_historical_observations: int = DEFAULT_MIN_COMPARABLE_OBSERVATIONS,
    default_unit: str = "INR_PER_QUINTAL",
) -> dict[str, Any]:
    """Evaluate C08 market evidence without merging incompatible varieties/grades or double-counting duplicates."""
    c_norm = commodity.strip().casefold()
    v_norm = variety.strip().casefold() if variety else None
    g_norm = grade.strip().casefold() if grade else None
    m_norm = market.strip().casefold() if market else None
    d_norm = district.strip().casefold() if district else None
    s_norm = state.strip().casefold() if state else None

    def _matches_location_and_crop(r: Mapping[str, Any], scope: str) -> bool:
        if not isinstance(r, Mapping):
            return False
        if not isinstance(r.get("commodity"), str) or r["commodity"].strip().casefold() != c_norm:
            return False
        if v_norm is not None:
            if not isinstance(r.get("variety"), str) or r["variety"].strip().casefold() != v_norm:
                return False
        if g_norm is not None:
            if not isinstance(r.get("grade"), str) or r["grade"].strip().casefold() != g_norm:
                return False
        if scope == "LOCAL" and m_norm is not None:
            if not isinstance(r.get("market"), str) or r["market"].strip().casefold() != m_norm:
                return False
        if scope in ("LOCAL", "DISTRICT") and d_norm is not None:
            if not isinstance(r.get("district"), str) or r["district"].strip().casefold() != d_norm:
                return False
        if scope in ("LOCAL", "DISTRICT", "STATE") and s_norm is not None:
            if not isinstance(r.get("state"), str) or r["state"].strip().casefold() != s_norm:
                return False
        return True

    scopes_to_try: list[tuple[str, bool]] = []
    if m_norm is not None:
        scopes_to_try.append(("LOCAL", False))
    if d_norm is not None:
        scopes_to_try.append(("DISTRICT", m_norm is not None))
    if s_norm is not None:
        scopes_to_try.append(("STATE", (m_norm is not None or d_norm is not None)))
    if (m_norm is None and d_norm is None and s_norm is None) or allow_national_fallback:
        scopes_to_try.append(("ALL_INDIA", (m_norm is not None or d_norm is not None or s_norm is not None)))

    for tier in ("RECENT", "HISTORICAL"):
        min_req = min_recent_observations if tier == "RECENT" else min_historical_observations
        for scope, broader_geo in scopes_to_try:
            # Group by exact (variety_norm, grade_norm) and deduplicate by (state, district, market, date)
            grouped_records: dict[tuple[str, str], dict[tuple[str, str, str, str], list[tuple[int, int, int]]]] = {}
            dates_by_group: dict[tuple[str, str], list[date]] = {}
            labels_by_group: dict[tuple[str, str], tuple[str, str]] = {}

            for r in rows:
                if not _matches_location_and_crop(r, scope):
                    continue
                obs_d = _parse_iso_date(r.get("date"))
                if obs_d is None:
                    continue
                fr = classify_freshness(
                    obs_d, reference_date, recent_days=recent_days, historical_days=historical_days
                )
                if tier == "RECENT" and fr != FreshnessStatus.RECENT:
                    continue
                if tier == "HISTORICAL" and fr not in (FreshnessStatus.RECENT, FreshnessStatus.HISTORICAL):
                    continue

                min_v = _to_decimal(r.get("min_price"))
                mod_v = _to_decimal(r.get("modal_price"))
                max_v = _to_decimal(r.get("max_price"))
                if min_v is None or mod_v is None or max_v is None:
                    continue
                if min_v <= 0 or mod_v <= 0 or max_v <= 0:
                    continue
                if min_v > max_v or mod_v < min_v or mod_v > max_v:
                    continue

                unit = str(r.get("unit") or default_unit)
                try:
                    p_min = convert_price_to_paise_per_kg(min_v, unit)
                    p_mod = convert_price_to_paise_per_kg(mod_v, unit)
                    p_max = convert_price_to_paise_per_kg(max_v, unit)
                except ValueError:
                    continue
                if p_min <= 0 or p_mod <= 0 or p_max <= 0:
                    continue

                raw_var = str(r.get("variety") or "").strip()
                raw_grd = str(r.get("grade") or "").strip()
                vg_key = (raw_var.casefold(), raw_grd.casefold())
                labels_by_group.setdefault(vg_key, (raw_var or "UNSPECIFIED", raw_grd or "UNSPECIFIED"))
                obs_key = (
                    str(r.get("state") or "").strip().casefold(),
                    str(r.get("district") or "").strip().casefold(),
                    str(r.get("market") or "").strip().casefold(),
                    obs_d.isoformat(),
                )
                grouped_records.setdefault(vg_key, {}).setdefault(obs_key, []).append(
                    (p_min, p_mod, p_max)
                )
                dates_by_group.setdefault(vg_key, []).append(obs_d)

            if not grouped_records:
                continue

            # Compute deduplicated stats per (variety, grade) group without silently merging!
            eligible_groups: list[dict[str, Any]] = []
            for vg_key, obs_map in grouped_records.items():
                dedup_modals: list[int] = []
                dedup_mins: list[int] = []
                dedup_maxs: list[int] = []
                conflicting_keys = 0
                deduplicated_extra = 0
                for entries in obs_map.values():
                    if len(entries) > 1:
                        if len(set(entries)) == 1:
                            deduplicated_extra += len(entries) - 1
                            p_min, p_mod, p_max = entries[0]
                            dedup_mins.append(p_min)
                            dedup_modals.append(p_mod)
                            dedup_maxs.append(p_max)
                        else:
                            conflicting_keys += 1
                    else:
                        p_min, p_mod, p_max = entries[0]
                        dedup_mins.append(p_min)
                        dedup_modals.append(p_mod)
                        dedup_maxs.append(p_max)

                if len(dedup_modals) >= min_req:
                    var_lbl, grd_lbl = labels_by_group[vg_key]
                    eligible_groups.append(
                        {
                            "variety": var_lbl,
                            "grade": grd_lbl,
                            "comparable_market_date_keys": len(dedup_modals),
                            "deduplicated_extra_rows": deduplicated_extra,
                            "conflicting_keys_excluded": conflicting_keys,
                            "observed_date_min": min(dates_by_group[vg_key]).isoformat(),
                            "observed_date_max": max(dates_by_group[vg_key]).isoformat(),
                            "median_modal_paise_per_kg": int(
                                Decimal(str(median(dedup_modals))).quantize(
                                    Decimal("1"), rounding=ROUND_HALF_UP
                                )
                            ),
                            "min_paise_per_kg": min(dedup_mins),
                            "max_paise_per_kg": max(dedup_maxs),
                        }
                    )

            if len(eligible_groups) == 1:
                g0 = eligible_groups[0]
                kind = "RECENT_CACHED" if tier == "RECENT" else "HISTORICAL"
                return {
                    "availability": kind,
                    "geographic_scope": scope,
                    "broader_geography_disclosed": broader_geo,
                    "wholesale_only": True,
                    **g0,
                }
            if len(eligible_groups) > 1:
                return {
                    "availability": "NEEDS_VARIETY_OR_GRADE_SELECTION",
                    "geographic_scope": scope,
                    "broader_geography_disclosed": broader_geo,
                    "reason": "Multiple distinct variety/grade groups present; incompatible varieties/grades are never merged.",
                    "compatibility_groups": eligible_groups,
                    "wholesale_only": True,
                }

    return {
        "availability": "UNAVAILABLE",
        "reason": f"Fewer than {min_historical_observations} comparable genuine observations within {historical_days}-day window (or no recent observations within {recent_days} days).",
        "wholesale_only": True,
    }


def audit_multi_commodity_snapshot_coverage(
    rows: Sequence[Mapping[str, Any]],
    *,
    reference_date: date,
    expected_commodities: Sequence[str] = (),
    expected_states: Sequence[str] = (),
    upstream_unavailable: bool = False,
) -> dict[str, Any]:
    """T15/G03: Audit broader genuine AGMARKNET coverage across commodities & states without fabricating holes."""
    if upstream_unavailable and not rows:
        return {
            "availability": "UNAVAILABLE",
            "total_rows": 0,
            "commodity_state_counts": {},
            "missing_commodities": sorted(set(expected_commodities)),
            "missing_states": sorted(set(expected_states)),
            "freshness_counts": {},
            "fabricated_prices_emitted": False,
        }

    combo_counts: Counter[tuple[str, str]] = Counter()
    seen_commodities: set[str] = set()
    seen_states: set[str] = set()
    freshness_counts: Counter[str] = Counter()
    historical_labeled_count = 0

    for row in rows:
        comm = str(row.get("commodity", "")).strip()
        st = str(row.get("state", "")).strip()
        unit = str(row.get("unit") or "INR_PER_QUINTAL").strip()
        obs_d = _parse_iso_date(row.get("observed_on") or row.get("date"))
        fr = classify_freshness(obs_d, reference_date)
        freshness_counts[fr.value] += 1
        if fr == FreshnessStatus.HISTORICAL:
            historical_labeled_count += 1
        try:
            p_min = convert_price_to_paise_per_kg(row.get("min_price"), unit)
            p_mod = convert_price_to_paise_per_kg(row.get("modal_price"), unit)
            p_max = convert_price_to_paise_per_kg(row.get("max_price"), unit)
        except ValueError:
            continue
        if p_mod <= 0 or not (p_min <= p_mod <= p_max) or fr == FreshnessStatus.FUTURE_DATED:
            continue
        if comm and st:
            seen_commodities.add(comm.casefold())
            seen_states.add(st.casefold())
            combo_counts[(comm, st)] += 1

    missing_comms = [c for c in expected_commodities if c.strip().casefold() not in seen_commodities]
    missing_sts = [s for s in expected_states if s.strip().casefold() not in seen_states]
    return {
        "availability": "OK" if combo_counts else "UNAVAILABLE",
        "total_rows": len(rows),
        "commodity_state_counts": {f"{c}::{s}": n for (c, s), n in sorted(combo_counts.items())},
        "missing_commodities": missing_comms,
        "missing_states": missing_sts,
        "freshness_counts": dict(freshness_counts),
        "historical_rows_labeled_historical": historical_labeled_count,
        "fabricated_prices_emitted": False,
    }


def render_human_report(report: MarketIntegrityReport) -> str:
    """Render concise human-readable report from MarketIntegrityReport."""
    d = report.to_dict()
    lines = [
        f"# Market Snapshot Integrity Report: {report.snapshot_file}",
        f"- Reference date: `{report.reference_date}`",
        f"- Schema rows: total={d['schema_validity']['total_rows']}, valid={d['schema_validity']['valid_rows']}, usable={d['schema_validity']['usable_rows']}, sub_paisa_unusable={d['schema_validity']['unusable_sub_paisa_rows']}, invalid={d['schema_validity']['invalid_rows']}",
        f"- Date range: `{d['schema_validity']['observed_date_min']}` to `{d['schema_validity']['observed_date_max']}`",
        f"- Manifest SHA-256 verified: `{d['source_provenance']['sha256_verified']}` | Row count verified: `{d['source_provenance']['row_count_verified']}`",
        f"- Source: `{d['source_provenance']['source']}` | Licence: `{d['source_provenance']['licence']}` | Retrieved: `{d['source_provenance']['retrieved_at']}`",
        f"- Freshness counts: `{json.dumps(d['data_freshness']['counts'])}`",
        f"- Duplicates: exact_groups={d['duplicates']['exact_duplicate_groups']}, conflicting_groups={d['duplicates']['conflicting_duplicate_groups']}, extra_rows={d['duplicates']['duplicate_extra_rows']}",
        f"- Range anomalies: {len(d['range_anomalies'])}",
        f"- Missing metadata counts: `{json.dumps(d['missing_metadata_counts'])}`",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate AGMARKNET-derived market snapshot integrity (offline)."
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=Path("data/snapshots/mandi-2026-11-29.jsonl.gz"),
        help="Path to snapshot .jsonl.gz or .jsonl",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/snapshots/manifest.json"),
        help="Path to manifest.json",
    )
    parser.add_argument(
        "--reference-date",
        default="2026-11-30",
        help="ISO date YYYY-MM-DD against which freshness is evaluated",
    )
    parser.add_argument("--human", action="store_true", help="Print human-readable summary instead of JSON")
    args = parser.parse_args(argv)

    snap = load_snapshot(args.snapshot, args.manifest)
    ref_d = date.fromisoformat(args.reference_date)
    report = validate_snapshot_integrity(snap, reference_date=ref_d)
    if args.human:
        print(render_human_report(report))
    else:
        print(json.dumps(report.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
