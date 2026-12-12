"""Exact confirmation phrases. A model cannot interpret speech as authority."""

from datetime import datetime
from typing import Any, Literal
from unicodedata import normalize

from shared.core import Principal, require

Decision = Literal["APPROVE", "REJECT"]
PHRASES = {
    "en": ("yes i approve", "no i reject"),
    "hi": ("हाँ मैं स्वीकार करता हूँ", "नहीं मैं अस्वीकार करता हूँ"),
    "te": ("అవును నేను ఆమోదిస్తున్నాను", "లేదు నేను తిరస్కరిస్తున్నాను"),
}


def classify(text: str, locale: str, confidence: float | None) -> tuple[Decision | None, str]:
    normalized = " ".join(normalize("NFC", text).casefold().split()).rstrip(".!।")
    phrases = PHRASES.get(locale)
    if not phrases or confidence is None or not 0.90 <= confidence <= 1:
        return None, normalized
    if normalized == phrases[0]:
        return "APPROVE", normalized
    if normalized == phrases[1]:
        return "REJECT", normalized
    return None, normalized


def assert_challenge(binding: dict[str, Any], p: Principal, phase: str, now: datetime, expected_hash: str) -> None:
    require(
        binding.get("phase") == phase
        and binding.get("session") == str(p.session_id)
        and binding.get("hash") == expected_hash
        and datetime.fromisoformat(binding["expires"]) > now,
        "VOICE_CHALLENGE_INACTIVE",
        409,
    )
