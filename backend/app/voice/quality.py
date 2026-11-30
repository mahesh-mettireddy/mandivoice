"""Reject unusable speech-recognition output before it reaches the agent (MV-01).

Small Whisper models can loop on one word or syllable, or stop mid-word with a replacement character. Such text
must never be planned on: the user is asked to retry or edit it instead. Pure functions, no I/O.
"""
from __future__ import annotations

import zlib
from collections import Counter

REPLACEMENT = "\ufffd"
MIN_LETTERS = 2


def assess(text: str, duration_s: float | None = None) -> str | None:
    """Return a reason code when the transcript is unusable, else None.

    Reasons: EMPTY, REPLACEMENT_CHAR, REPEATED_TOKEN, LOW_VARIETY, COMPRESSIBLE, TOO_FAST.
    """
    t = (text or "").strip()
    letters = [c for c in t if c.isalpha()]
    if len(letters) < MIN_LETTERS:
        return "EMPTY"
    if REPLACEMENT in t:
        return "REPLACEMENT_CHAR"
    words = t.split()
    # one token repeated four or more times in a row ("रुपये रुपये रुपये रुपये")
    run, prev = 1, None
    for w in words:
        run = run + 1 if w.casefold() == prev else 1
        prev = w.casefold()
        if run >= 4:
            return "REPEATED_TOKEN"
    # a few tokens make up almost the whole transcript
    if len(words) >= 8 and len({w.casefold() for w in words}) / len(words) < 0.4:
        return "LOW_VARIETY"
    top = Counter(w.casefold() for w in words).most_common(1)
    if len(words) >= 6 and top and top[0][1] / len(words) > 0.5:
        return "LOW_VARIETY"
    # long strings with no spaces that repeat a syllable compress extremely well
    raw = t.encode("utf-8")
    if len(raw) >= 90 and len(zlib.compress(raw)) / len(raw) < 0.22:
        return "COMPRESSIBLE"
    # more words per second than a person can speak
    if duration_s and duration_s > 0 and len(words) / duration_s > 6.5 and len(words) >= 12:
        return "TOO_FAST"
    return None

def clean_for_edit(text: str, max_words: int = 12, max_chars: int = 120) -> str:
    """A short, safe version of an unusable transcript to prefill the edit box: no replacement characters, no repeats."""
    words: list[str] = []
    for w in (text or "").replace(REPLACEMENT, " ").split():
        if words and words[-1].casefold() == w.casefold():
            continue
        words.append(w)
        if len(words) >= max_words:
            break
    return " ".join(words)[:max_chars].strip()
