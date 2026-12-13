"""Retention and bounded text transformations for user-visible Wishu history."""

import os
import re

from shared.core import require

DEFAULT_HISTORY_DAYS = 30
MAX_HISTORY_DAYS = 90
_CREDENTIAL = re.compile(
    r"(?i)(?:\b(?:password|passwd|api[_ -]?key|access[_ -]?token|secret)\s*[:=]\s*[^\s]+"
    r"|\bBearer\s+[A-Za-z0-9_.+/=-]{12,}"
    r"|\b(?:gh[pousr]_|github_pat_|AIza)[A-Za-z0-9_\-]{20,}"
    r"|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----)"
)


def history_days() -> int:
    days = int(os.getenv("HISTORY_RETENTION_DAYS", str(DEFAULT_HISTORY_DAYS)))
    if not 1 <= days <= MAX_HISTORY_DAYS:
        raise ValueError("HISTORY_RETENTION_DAYS must be between 1 and 90")
    return days


def check_dialogue(text: str) -> None:
    require(not _CREDENTIAL.search(text), "CREDENTIAL_LIKE_INPUT")


def safe_visible(text: str) -> str:
    return _CREDENTIAL.sub("[redacted]", text)
