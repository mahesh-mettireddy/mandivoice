"""Module 4 — Market-Data Integrity Checker (G03, C08)."""

from verification.market.reader import SnapshotData, SnapshotManifest, load_snapshot
from verification.market.validator import (
    DEFAULT_HISTORICAL_DAYS,
    DEFAULT_MIN_COMPARABLE_OBSERVATIONS,
    DEFAULT_RECENT_DAYS,
    FreshnessStatus,
    MarketIntegrityReport,
    convert_price_to_paise_per_kg,
    evaluate_comparable_evidence,
    render_human_report,
    validate_snapshot_integrity,
)

__all__ = [
    "DEFAULT_HISTORICAL_DAYS",
    "DEFAULT_MIN_COMPARABLE_OBSERVATIONS",
    "DEFAULT_RECENT_DAYS",
    "FreshnessStatus",
    "MarketIntegrityReport",
    "SnapshotData",
    "SnapshotManifest",
    "convert_price_to_paise_per_kg",
    "evaluate_comparable_evidence",
    "load_snapshot",
    "render_human_report",
    "validate_snapshot_integrity",
]
