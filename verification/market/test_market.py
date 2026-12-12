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
        # Hyderabad has 3 Tomato rows -> DISTRICT scope HISTORICAL (no broader geo needed)
        hyd = evaluate_comparable_evidence(
            snap.rows,
            commodity="Tomato",
            district="Hyderabad",
            state="Telangana",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(hyd["availability"], "HISTORICAL")
        self.assertEqual(hyd["geographic_scope"], "DISTRICT")
        self.assertFalse(hyd["broader_geography_disclosed"])
        self.assertEqual(hyd["comparable_market_date_keys"], 3)
        self.assertGreater(hyd["min_paise_per_kg"], 0)

        # Annamayya has only 1 Tomato row -> widens to ALL_INDIA with broader_geography_disclosed=True
        anna = evaluate_comparable_evidence(
            snap.rows,
            commodity="Tomato",
            district="Annamayya",
            state="Andhra Pradesh",
            reference_date=date(2026, 12, 12),
        )
        self.assertEqual(anna["availability"], "HISTORICAL")
        self.assertTrue(anna["broader_geography_disclosed"])
        self.assertGreater(anna["min_paise_per_kg"], 0)  # excludes 0.01 Patti APMC anomaly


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


if __name__ == "__main__":
    unittest.main()
