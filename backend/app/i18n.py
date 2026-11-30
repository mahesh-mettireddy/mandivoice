"""Template rendering for display and speech. Every number, party and status comes from stored values (D3, ADR-005)."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .domain.resolve import _commodities, _geo
from .domain.units import fmt_kg, fmt_rupees
from .voice.speechtext import number_to_words, to_speech

RES = Path(__file__).parent / "resources"
LANGS = ("en", "hi", "te")
MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "te": ["జనవరి", "ఫిబ్రవరి", "మార్చి", "ఏప్రిల్", "మే", "జూన్", "జూలై", "ఆగస్టు", "సెప్టెంబర్", "అక్టోబర్", "నవంబర్", "డిసెంబర్"],
}


@lru_cache(maxsize=8)
def _catalog(lang: str) -> dict[str, str]:
    base = yaml.safe_load((RES / "i18n" / "en.yaml").read_text(encoding="utf-8"))
    if lang != "en" and (RES / "i18n" / f"{lang}.yaml").exists():
        base = {**base, **yaml.safe_load((RES / "i18n" / f"{lang}.yaml").read_text(encoding="utf-8"))}
    return base


def has_catalog(lang: str) -> bool:
    return lang in LANGS


def tpl(tid: str, lang: str) -> str:
    return _catalog(lang if lang in LANGS else "en")[tid]


def local_commodity(canonical: str, lang: str) -> str:
    for e in _commodities():
        if e["name"] == canonical:
            if lang in ("hi", "te") and e.get(lang):
                return e[lang][0]
            return e["en"][0].title() if e.get("en") else canonical
    return canonical


def local_place(state: str | None, district: str | None, lang: str) -> str:
    if district:
        for d in _geo()["districts"]:
            if d["name"] == district and (not state or d["state"] == state):
                if lang in ("hi", "te") and d.get(lang):
                    return d[lang][0]
                return d["en"][0].title()
        return district
    if state:
        for s in _geo()["states"]:
            if s["name"] == state:
                return s[lang][0] if lang in ("hi", "te") and s.get(lang) else state
    return ""


_ALL_INDIA = {"en": "all India", "hi": "पूरे भारत", "te": "భారతదేశం మొత్తం"}
_ALL_INDIA_CLAUSE = {"en": " across India", "hi": " पूरे भारत में", "te": " భారతదేశం అంతటా"}


def scope_text(scope: str, state: str | None, district: str | None, lang: str) -> str:
    """The geography a price card actually covers: a district, a state, or all India (MV-04)."""
    if scope == "district":
        return local_place(state, district, lang)
    if scope == "state":
        return local_place(state, None, lang)
    return _ALL_INDIA.get(lang, _ALL_INDIA["en"])


def scope_clause(scope: str, state: str | None, district: str | None, lang: str) -> str:
    if scope == "all_india":
        return _ALL_INDIA_CLAUSE.get(lang, _ALL_INDIA_CLAUSE["en"])
    return place_clause(scope_text(scope, state, district, lang), lang)


def place_clause(place: str, lang: str) -> str:
    if not place:
        return ""
    return {"en": f" in {place}", "hi": f" {place} में", "te": f" {place} లో"}.get(lang, f" in {place}")


def money(paise: int, lang: str, speech: bool = False) -> str:
    if not speech:
        return f"₹{fmt_rupees(paise)}"
    r, p = divmod(int(paise), 100)
    c = _catalog(lang)
    out = f"{number_to_words(r, lang)} {c['rupees_word']}"
    if p:
        out += f" {number_to_words(p, lang)} {c['paise_word']}"
    return out


def qty(grams: int, lang: str, speech: bool = False) -> str:
    kg = fmt_kg(grams)
    if speech and "." not in kg:
        return f"{number_to_words(int(kg), lang)} {_catalog(lang)['unit_word_kg']}"
    return f"{kg} kg" if not speech else f"{kg} {_catalog(lang)['unit_word_kg']}"


def fdate(iso: str, lang: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS.get(lang, MONTHS['en'])[d.month - 1]}"


def freshness_text(fresh: str, obs_date: str | None, lang: str) -> str:
    key = {"today": "fresh_today", "recent": "fresh_recent"}.get(fresh, "fresh_old")
    return tpl(key, lang).format(date=fdate(obs_date, lang) if obs_date else "")


def render(tid: str, lang: str, params: dict[str, Any] | None = None, *, speech: bool = False) -> str:
    text = tpl(tid, lang).format(**{k: ("" if v is None else v) for k, v in (params or {}).items()})
    return to_speech(text, lang if lang in LANGS else "en") if speech else text.strip()


@lru_cache(maxsize=1)
def languages() -> list[dict[str, Any]]:
    reg = yaml.safe_load((RES / "languages.yaml").read_text(encoding="utf-8"))
    status = json.loads((RES / "language_status.json").read_text(encoding="utf-8"))
    return [{**l, "status": status.get(l["code"], "unavailable"), "ui_catalog": l["code"] in LANGS} for l in reg]


def _d(v: Any) -> Decimal:
    return Decimal(str(v))
