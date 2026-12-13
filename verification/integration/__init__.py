"""Isolated C1 integration & PostgreSQL 16 acceptance verification harness."""

from verification.integration.config import (
    BlockedExternalDependency,
    HarnessConfigError,
    TargetConfig,
    load_target_config_from_env,
)
from verification.integration.evidence import (
    EXIT_BLOCKED,
    EXIT_FAIL,
    EXIT_PASS,
    SuiteRunRecorder,
    check_canary_absent,
    sanitize_evidence_payload,
)

__all__ = [
    "BlockedExternalDependency",
    "EXIT_BLOCKED",
    "EXIT_FAIL",
    "EXIT_PASS",
    "HarnessConfigError",
    "SuiteRunRecorder",
    "TargetConfig",
    "check_canary_absent",
    "load_target_config_from_env",
    "sanitize_evidence_payload",
]
