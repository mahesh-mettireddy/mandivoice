"""Turn display text into text a TTS voice can read: numbers as words, no currency symbols, script-conformant (R-VOICE-05.3).

The Indic Tiny TTS Telugu card says currency, decimals and Latin text are skipped, so we never rely on them.
"""
from __future__ import annotations

import re

from ..domain.numbers import _HI_0_99

EN_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
EN_TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

TE_ONES = ["సున్నా", "ఒకటి", "రెండు", "మూడు", "నాలుగు", "ఐదు", "ఆరు", "ఏడు", "ఎనిమిది", "తొమ్మిది", "పది", "పదకొండు", "పన్నెండు",
           "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు", "పదిహేడు", "పద్దెనిమిది", "పంతొమ్మిది"]
TE_TENS = ["", "", "ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్బై", "ఎనభై", "తొంభై"]


def _en_99(n: int) -> str:
    if n < 20:
        return EN_ONES[n]
    t, o = divmod(n, 10)
    return EN_TENS[t] + (f"-{EN_ONES[o]}" if o else "")


def _en(n: int) -> str:
    if n < 100:
        return _en_99(n)
    for div, name in ((10_000_000, "crore"), (100_000, "lakh"), (1000, "thousand"), (100, "hundred")):
        if n >= div:
            q, r = divmod(n, div)
            return f"{_en(q)} {name}" + (f" {_en(r)}" if r else "")
    return str(n)


def _hi(n: int) -> str:
    if n < 100:
        return _HI_0_99[n]
    for div, name in ((10_000_000, "करोड़"), (100_000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        if n >= div:
            q, r = divmod(n, div)
            return f"{_hi(q)} {name}" + (f" {_hi(r)}" if r else "")
    return str(n)


def _te_99(n: int) -> str:
    if n < 20:
        return TE_ONES[n]
    t, o = divmod(n, 10)
    return TE_TENS[t] + (f" {TE_ONES[o]}" if o else "")


def _te(n: int) -> str:
    if n < 100:
        return _te_99(n)
    if n < 1000:
        h, r = divmod(n, 100)
        if h == 1:
            return "నూట " + _te_99(r) if r else "వంద"
        return f"{_te_99(h)} వందల" + (f" {_te(r)}" if r else "")
    if n < 100_000:
        k, r = divmod(n, 1000)
        if k == 1:
            return "వెయ్యి" + (f" {_te(r)}" if r else "")
        return f"{_te(k)} వేల" + (f" {_te(r)}" if r else "")
    if n < 10_000_000:
        l, r = divmod(n, 100_000)
        return ("లక్ష" if l == 1 else f"{_te(l)} లక్షల") + (f" {_te(r)}" if r else "")
    c, r = divmod(n, 10_000_000)
    return f"{_te(c)} కోట్ల" + (f" {_te(r)}" if r else "")


def number_to_words(n: int, lang: str) -> str:
    n = int(n)
    return {"hi": _hi, "te": _te}.get(lang, _en)(n)


_WORDS_AND = {"en": "and", "hi": "और", "te": "మరియు"}
_POINT = {"en": "point", "hi": "दशमलव", "te": "పాయింట్"}


def to_speech(text: str, lang: str) -> str:
    """Replace digits with words, drop symbols; for Indic voices drop Latin words (the model skips them anyway)."""
    text = text.replace("₹", " ").replace("%", " ")

    def dec(m: re.Match[str]) -> str:
        whole, frac = m.group(1), m.group(2)
        return number_to_words(int(whole), lang) + f" {_POINT.get(lang, 'point')} " + " ".join(number_to_words(int(d), lang) for d in frac)

    text = re.sub(r"(\d+)\.(\d+)", dec, text)
    text = re.sub(r"\d{1,9}", lambda m: number_to_words(int(m.group(0)), lang), text.replace(",", ""))
    if lang in ("hi", "te"):
        text = re.sub(r"[A-Za-z][A-Za-z0-9\-/.]*", " ", text)
    text = re.sub(r"[\"“”*_#<>|/\\]", " ", text)
    return re.sub(r"\s+", " ", text).strip()
