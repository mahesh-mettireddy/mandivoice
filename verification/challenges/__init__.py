"""Module 3 — Off-Script Mentor Challenge Suite (G01-G11)."""

from verification.challenges.evaluator import (
    evaluate_challenge_results,
    gate_coverage_report,
    instantiate_challenge,
    render_challenge_cards,
    select_scenarios,
)
from verification.challenges.schema import (
    ALL_GATES,
    ChallengeScenario,
    ChallengeValidationError,
    load_and_validate_scenarios,
    validate_mentor_parameters,
    validate_scenarios_data,
)

__all__ = [
    "ALL_GATES",
    "ChallengeScenario",
    "ChallengeValidationError",
    "evaluate_challenge_results",
    "gate_coverage_report",
    "instantiate_challenge",
    "load_and_validate_scenarios",
    "render_challenge_cards",
    "select_scenarios",
    "validate_mentor_parameters",
    "validate_scenarios_data",
]
