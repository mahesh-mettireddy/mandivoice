"""Module 5 — Acceptance Evidence & Reporting (G01-G11, B16, C15)."""

from verification.reporting.aggregator import (
    ALLOWED_EXEC_STATUSES,
    ALLOWED_IMPL_STATUSES,
    build_acceptance_report,
    compute_nearest_rank_percentile,
    redact_sensitive_text,
)
from verification.reporting.ingest import (
    EvidenceValidationError,
    parse_challenge_report_json,
    parse_junit_xml,
    parse_market_report_json,
    parse_oracle_comparison_json,
    parse_responsive_report_json,
    parse_toolkit_summary_json,
    parse_voice_eval_json,
)
from verification.reporting.render import (
    render_html_report,
    render_json_report,
    render_markdown_summary,
)

__all__ = [
    "ALLOWED_EXEC_STATUSES",
    "ALLOWED_IMPL_STATUSES",
    "EvidenceValidationError",
    "build_acceptance_report",
    "compute_nearest_rank_percentile",
    "parse_challenge_report_json",
    "parse_junit_xml",
    "parse_market_report_json",
    "parse_oracle_comparison_json",
    "parse_responsive_report_json",
    "parse_toolkit_summary_json",
    "parse_voice_eval_json",
    "redact_sensitive_text",
    "render_html_report",
    "render_json_report",
    "render_markdown_summary",
]
