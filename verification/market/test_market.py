"""Positive and negative tests for Module 4 market-data integrity checker (G03/C08)."""

from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from verification.market import (
    FreshnessStatus,
    convert_price_to_paise_per_kg,
    evaluate_comparable_evidence,
    load_snapshot,
    render_human_report,
    validate_snapshot_integrity,
)
from verification.market.validator import classify_freshness

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_SNAPSHOT = REPO_ROOT / "data" / "snapshots" / "mandi-2026-11-29.jsonl.gz"
REAL_MANIFEST = REPO_ROOT / "data" / "snapshots" / "manifest.json"


class TestGenuineSnapshotAudit(unittest.TestCase):
    def test_genuine_snapshot_integrity_and_findings(self) -> None:
        snap = load_snapshot(REAL_SNAPSHOT, REAL_MANIFEST)
        self.assertTrue(snap.sha256_verified)
        self.assertTrue(snap.row_count_verified)
        self.assertEqual(len(snap.rows), 5704)

        # Freshness relative to 2026-11-30 (1 day old -> RECENT)
        rep_recent = validate_snapshot_integrity(snap, reference_date=date(2026, 11, 30))
        self.assertEqual(rep_recent.data_freshness["counts"]["RECENT"], 5704)
        self.assertEqual(rep_recent.schema_validity["valid_rows"], 5704)
        self.assertEqual(rep_recent.schema_validity["usable_rows"], 5700)
        self.assertEqual(rep_recent.schema_validity["unusable_sub_paisa_rows"], 4)
        self.assertFalse(rep_recent.source_provenance["independently_authenticated"])

        # Freshness relative to 2026-12-12 (13 days old -> HISTORICAL, NOT corrupt)
        rep_hist = validate_snapshot_integrity(snap, reference_date=date(2026, 12, 12))
        self.assertEqual(rep_hist.data_freshness["counts"]["HISTORICAL"], 5704)
        self.assertEqual(rep_hist.schema_validity["invalid_rows"], 0)
        # Real Patti APMC 0.01 INR/quintal rows flagged as rounding to zero paise/kg
        self.assertEqual(len(rep_hist.range_anomalies), 4)
        self.assertTrue(
            all(a["reason"] == "rounds_to_zero_paise_per_kg" for a in rep_hist.range_anomalies)
        )
        human = render_human_report(rep_hist)
        self.assertIn("mandi-2026-11-29.jsonl.gz", human)

    def test_genuine_snapshot_comparable_evidence_queries(self) -> None:
        snap = load_snapshot(REAL_SNAPSHOT, REAL_MANIFEST)
        # On 2026-11-30 (RECENT <= 3 days), Hyderabad has two distinct (variety, grade) groups -> never merged!
        hyd_unspec = evaluate_comparable_evidence(
            snap.rows,
            commodity="Tomato",
            district="Hyderabad",
            state="Telangana",
            reference_date=date(2026, 11, 30),
        )
        self.assertEqual(hyd_unspec["availability"], "NEEDS_VARIETY_OR_GRADE_SELECTION")
        self.assertEqual(len(hyd_unspec["compatibility_groups"]), 2)

        # Specifying Deshi / Grade A on 2026-11-30 returns RECENT_CACHED with 2 keys (no 3-key requirement on recent)
        hyd_recent = evaluate_comparable_evidence(
            snap.rows,
            commodity="Tomato",
            variety="Deshi",
            grade="Grade A",
            district="Hyderabad",
            state="Telangana",
            reference_date=date(2026, 11, 30),
        )
        self.assertEqual(hyd_recent["availability"], "RECENT_CACHED")
        self.assertEqual(hyd_recent["geographic_scope"], "DISTRICT")
        self.assertEqual(hyd_recent["comparable_market_date_keys"], 2)

        # On 2026-12-12 (HISTORICAL), Hyderabad alone lacks 3 Deshi/Grade A keys -> does NOT fall back to ALL_INDIA by default
        hyd_hist_local = evaluate_comparable_evidence(
            snap.rows,
            commodity="Tomato",
            variety="Deshi",
            grade="Grade A",
            district="Hyderabad",
            state="Telangana",
            reference_date=date(2026, 12, 12),
        )
        self.assertNotEqual(hyd_hist_local.get("geographic_scope"), "ALL_INDIA")

        # Explicit allow_national_fallback=True discloses broader ALL_INDIA scope and excludes 0.01 anomaly
        anna = evaluate_comparable_evidence(
            snap.rows,
            commodity="Tomato",
            variety="Local",
            grade="FAQ",
            district="Annamayya",
            state="Andhra Pradesh",
            allow_national_fallback=True,
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(anna["availability"], "HISTORICAL")
        self.assertEqual(anna["geographic_scope"], "ALL_INDIA")
        self.assertTrue(anna["broader_geography_disclosed"])
        self.assertGreater(anna["min_paise_per_kg"], 0)


class TestFictionalNegativeAndUnitChecks(unittest.TestCase):
    def test_decimal_unit_conversion_and_half_up_rounding(self) -> None:
        self.assertEqual(convert_price_to_paise_per_kg(2300, "INR_PER_QUINTAL"), 2300)
        self.assertEqual(convert_price_to_paise_per_kg("23.455", "INR_PER_KG"), 2346)
        self.assertEqual(convert_price_to_paise_per_kg("2345.5", "INR_PER_QUINTAL"), 2346)
        with self.assertRaises(ValueError):
            convert_price_to_paise_per_kg(-100, "INR_PER_QUINTAL")
        with self.assertRaises(ValueError):
            convert_price_to_paise_per_kg(100, "INR_PER_BAG")

    def test_freshness_policy_boundaries(self) -> None:
        ref = date(2026, 12, 12)
        self.assertEqual(classify_freshness(date(2026, 12, 10), ref), FreshnessStatus.RECENT)
        self.assertEqual(classify_freshness(date(2026, 12, 9), ref), FreshnessStatus.RECENT)
        self.assertEqual(classify_freshness(date(2026, 12, 8), ref), FreshnessStatus.HISTORICAL)
        self.assertEqual(classify_freshness(date(2026, 11, 12), ref), FreshnessStatus.HISTORICAL)
        self.assertEqual(classify_freshness(date(2026, 11, 11), ref), FreshnessStatus.STALE)
        self.assertEqual(classify_freshness(date(2026, 12, 15), ref), FreshnessStatus.FUTURE_DATED)
        self.assertEqual(classify_freshness(None, ref), FreshnessStatus.MISSING_DATE)

    def test_detects_bad_hash_duplicates_range_errors_and_missing_metadata(self) -> None:
        fictional_rows = [
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M1", "date": "2026-12-11", "min_price": 1500, "modal_price": 2000, "max_price": 2500},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M1", "date": "2026-12-11", "min_price": 1500, "modal_price": 2100, "max_price": 2500},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M2", "date": "2026-12-11", "min_price": 3000, "modal_price": 2000, "max_price": 2500},
            {"commodity": "Tomato", "variety": "Hybrid", "grade": "A", "state": "TS", "district": "D1", "market": "M3", "date": "2026-10-01", "min_price": 1800, "modal_price": 1900, "max_price": 2000},
        ]
        with tempfile.TemporaryDirectory() as td:
            p_snap = Path(td) / "fictional.jsonl.gz"
            with gzip.open(p_snap, "wt", encoding="utf-8") as fh:
                for r in fictional_rows:
                    fh.write(json.dumps(r) + "\n")
            p_man = Path(td) / "manifest.json"
            p_man.write_text(
                json.dumps({"file": "fictional.jsonl.gz", "sha256": "0" * 64, "rows": 99}),
                encoding="utf-8",
            )
            snap = load_snapshot(p_snap, p_man)
            self.assertFalse(snap.sha256_verified)
            self.assertFalse(snap.row_count_verified)

            rep = validate_snapshot_integrity(snap, reference_date=date(2026, 12, 12))
            self.assertIsNone(rep.source_provenance["retrieved_at"])  # never fabricated
            self.assertEqual(rep.duplicates["conflicting_duplicate_groups"], 1)
            self.assertEqual(rep.schema_validity["invalid_rows"], 1)
            self.assertEqual(rep.data_freshness["counts"]["STALE"], 1)
            # Stale genuine row is NOT counted as schema-invalid
            self.assertEqual(rep.schema_validity["valid_rows"], 3)

        # Incompatible varieties are never silently merged; <3 keys yields UNAVAILABLE
        res_hybrid = evaluate_comparable_evidence(
            fictional_rows,
            commodity="Tomato",
            variety="Hybrid",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(res_hybrid["availability"], "UNAVAILABLE")


class TestHardenedMarketV2(unittest.TestCase):
    def test_mk01_mk02_mk03_deduplication_conflicting_rows_and_modal_bounds(self) -> None:
        # Exact duplicate collapses to 1 observation; conflicting duplicate excluded; modal > max excluded
        rows = [
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M1", "date": "2026-12-01", "min_price": 1000, "modal_price": 1500, "max_price": 2000},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M1", "date": "2026-12-01", "min_price": 1000, "modal_price": 1500, "max_price": 2000},  # exact dup
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M2", "date": "2026-12-01", "min_price": 1000, "modal_price": 2000, "max_price": 2500},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M3", "date": "2026-12-01", "min_price": 1000, "modal_price": 9000, "max_price": 2000},  # modal > max invalid!
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M4", "date": "2026-12-01", "min_price": 1000, "modal_price": 1800, "max_price": 2200},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M4", "date": "2026-12-01", "min_price": 1000, "modal_price": 1900, "max_price": 2200},  # conflicting dup!
        ]
        # Only M1 (1 key) and M2 (1 key) are valid unique keys -> 2 < 3 historical keys -> UNAVAILABLE!
        res = evaluate_comparable_evidence(
            rows,
            commodity="Tomato",
            variety="Local",
            grade="A",
            district="D1",
            state="TS",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(res["availability"], "UNAVAILABLE")

        # Add a third distinct clean key M5 -> becomes HISTORICAL, M3/M4 excluded, M1 deduplicated
        rows.append({"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M5", "date": "2026-12-01", "min_price": 1200, "modal_price": 2200, "max_price": 2600})
        res_ok = evaluate_comparable_evidence(
            rows,
            commodity="Tomato",
            variety="Local",
            grade="A",
            district="D1",
            state="TS",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(res_ok["availability"], "HISTORICAL")
        self.assertEqual(res_ok["comparable_market_date_keys"], 3)
        self.assertEqual(res_ok["deduplicated_extra_rows"], 1)
        self.assertEqual(res_ok["conflicting_keys_excluded"], 1)
        self.assertEqual(res_ok["median_modal_paise_per_kg"], 2000)

    def test_mk04_nan_infinity_huge_numbers_and_bad_types_do_not_crash(self) -> None:
        from verification.market import SnapshotData

        bad_rows = (
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M1", "date": "2026-12-10", "min_price": "NaN", "modal_price": 2000, "max_price": 2500},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M2", "date": "2026-12-10", "min_price": float("inf"), "modal_price": 2000, "max_price": 2500},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M3", "date": "2026-12-10", "min_price": 1000, "modal_price": "1e30", "max_price": "1e31"},
            {"commodity": 123, "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M4", "date": "bad-date", "min_price": 1000, "modal_price": None, "max_price": 2000},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M5", "date": "2026-12-15", "min_price": 1000, "modal_price": 1500, "max_price": 2000},
        )
        snap = SnapshotData(Path("bad.jsonl"), None, None, "0" * 64, None, None, bad_rows)
        rep = validate_snapshot_integrity(snap, reference_date=date(2026, 12, 12))
        self.assertEqual(rep.schema_validity["total_rows"], 5)
        self.assertEqual(rep.schema_validity["invalid_rows"], 4)
        self.assertEqual(rep.data_freshness["counts"]["FUTURE_DATED"], 1)

    def test_mk05_mk06_recent_local_single_observation_and_no_all_india_misrepresentation(self) -> None:
        rows = [
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "TS", "district": "D1", "market": "M1", "date": "2026-12-11", "min_price": 1800, "modal_price": 2000, "max_price": 2200},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "MH", "district": "Pune", "market": "P1", "date": "2026-12-01", "min_price": 2500, "modal_price": 2800, "max_price": 3000},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "KA", "district": "Kolar", "market": "K1", "date": "2026-12-01", "min_price": 2400, "modal_price": 2600, "max_price": 2900},
            {"commodity": "Tomato", "variety": "Local", "grade": "A", "state": "AP", "district": "Madanapalle", "market": "A1", "date": "2026-12-01", "min_price": 2100, "modal_price": 2300, "max_price": 2500},
        ]
        # Single recent local observation within 3 days is usable as RECENT_CACHED at LOCAL scope
        recent = evaluate_comparable_evidence(
            rows,
            commodity="Tomato",
            variety="Local",
            grade="A",
            market="M1",
            district="D1",
            state="TS",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(recent["availability"], "RECENT_CACHED")
        self.assertEqual(recent["geographic_scope"], "LOCAL")
        self.assertFalse(recent["broader_geography_disclosed"])

        # Another district in TS widens to STATE with broader_geography_disclosed=True
        ts_state = evaluate_comparable_evidence(
            rows,
            commodity="Tomato",
            variety="Local",
            grade="A",
            district="Warangal",
            state="TS",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(ts_state["availability"], "RECENT_CACHED")
        self.assertEqual(ts_state["geographic_scope"], "STATE")
        self.assertTrue(ts_state["broader_geography_disclosed"])

        # Query for another state with no data returns UNAVAILABLE rather than silently serving ALL_INDIA
        missing_state = evaluate_comparable_evidence(
            rows,
            commodity="Tomato",
            variety="Local",
            grade="A",
            district="Ernakulam",
            state="KL",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(missing_state["availability"], "UNAVAILABLE")

    def test_t15_broad_agmarknet_multi_commodity_coverage_and_timeout_safety(self) -> None:
        from verification.market.validator import audit_multi_commodity_snapshot_coverage

        ref = date(2026, 12, 12)
        rows = [
            {"commodity": "Tomato", "state": "TS", "district": "Rangareddy", "market": "Bowenpally", "date": "2026-12-11", "min_price": 2000, "modal_price": 2500, "max_price": 2800},
            {"commodity": "Onion", "state": "MH", "district": "Nashik", "market": "Lasalgaon", "date": "2026-12-01", "min_price": 1800, "modal_price": 2100, "max_price": 2400},
        ]
        cov = audit_multi_commodity_snapshot_coverage(
            rows,
            reference_date=ref,
            expected_commodities=["Tomato", "Onion", "Chilli"],
            expected_states=["TS", "MH", "AP"],
        )
        self.assertEqual(cov["commodity_state_counts"]["Tomato::TS"], 1)
        self.assertEqual(cov["commodity_state_counts"]["Onion::MH"], 1)
        self.assertEqual(cov["missing_commodities"], ["Chilli"])
        self.assertEqual(cov["missing_states"], ["AP"])
        self.assertEqual(cov["historical_rows_labeled_historical"], 1)
        self.assertFalse(cov["fabricated_prices_emitted"])

        down = audit_multi_commodity_snapshot_coverage([], reference_date=ref, upstream_unavailable=True)
        self.assertEqual(down["availability"], "UNAVAILABLE")
        self.assertFalse(down["fabricated_prices_emitted"])


if __name__ == "__main__":
    unittest.main()
