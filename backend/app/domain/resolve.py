"""Commodity and place resolution from spoken or typed text, by lexicon (R-DATA-08, R-DATA-09).

The model's own guess is never trusted here: names are resolved by code from the user's transcript.
"""
from __future__ import annotations

import difflib
import re
import sqlite3
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

LEX = Path(__file__).resolve().parent.parent / "resources" / "lexicon"


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = s.replace("\u200c", "").replace("\u200d", "")
    return re.sub(r"[\s.,;:!?।()\[\]\"'`]+", " ", s).strip()


def _is_latin(s: str) -> bool:
    return all(ord(c) < 0x250 for c in s if c.isalpha())


@lru_cache(maxsize=1)
def _commodities() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = yaml.safe_load((LEX / "commodities.yaml").read_text(encoding="utf-8"))
    return data


@lru_cache(maxsize=1)
def _geo() -> dict[str, Any]:
    geo: dict[str, Any] = yaml.safe_load((LEX / "geography.yaml").read_text(encoding="utf-8"))
    return geo


def _contains(text: str, alias: str) -> bool:
    a = _norm(alias)
    if not a:
        return False
    if _is_latin(a):
        return re.search(rf"(?<![a-z0-9]){re.escape(a)}(?:s|es)?(?![a-z0-9])", text) is not None
    return a in text


def resolve_commodity(text: str, conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    """Return candidates [{name, score}] best first. One entry = resolved; several = ask the user (R-DATA-08.2)."""
    t = _norm(text)
    found: dict[str, int] = {}
    for e in _commodities():
        best = 0
        for lang in ("en", "hi", "te"):
            for a in e.get(lang, []):
                if _contains(t, a):
                    best = max(best, len(_norm(a)))
        if e["name"].casefold() in t:
            best = max(best, len(e["name"]))
        if best:
            found[e["name"]] = best
    names: list[str] = []
    if conn is not None:
        names = [r[0] for r in conn.execute("SELECT name FROM commodity_names")]
        for n in names:
            base = re.sub(r"\(.*?\)", "", n).strip().casefold()
            if len(base) >= 4 and _contains(t, base) and n not in found:
                found[n] = len(base)
    if found:
        # a longer alias that contains a shorter one wins (green banana over banana)
        top = max(found.values())
        kept = [(n, s) for n, s in found.items() if s >= top - 2 or n.casefold() in t]
        kept.sort(key=lambda x: -x[1])
        return [{"name": n, "score": 1.0 if s == top else 0.8} for n, s in kept[:3]]
    # fuzzy fallback for ASR spelling noise (Latin only)
    vocab: dict[str, str] = {}
    for e in _commodities():
        for a in e.get("en", []):
            vocab[_norm(a)] = e["name"]
    for tok in re.findall(r"[a-z]{4,}", t):
        if tok in {"what", "which", "where", "when", "that", "this", "with", "want", "have", "need"}:
            continue
        m = difflib.get_close_matches(tok, list(vocab), n=1, cutoff=0.82)
        if m:
            found[vocab[m[0]]] = 1
    return [{"name": n, "score": 0.7} for n in list(found)[:3]]


def resolve_place(text: str, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Return {state, district, candidates}. Unknown places give None values (the agent asks)."""
    t = _norm(text)
    g = _geo()
    dist: list[tuple[int, dict[str, Any]]] = []
    for d in g["districts"]:
        for lang in ("en", "hi", "te"):
            for a in d.get(lang, []):
                if _contains(t, a):
                    dist.append((len(_norm(a)), d))
    if not dist and conn is not None:
        for r in conn.execute("SELECT state, district FROM district_names"):
            if len(r["district"]) >= 4 and _contains(t, r["district"]):
                dist.append((len(r["district"]), {"state": r["state"], "name": r["district"]}))
    if dist:
        dist.sort(key=lambda x: -x[0])
        d = dist[0][1]
        distinct = {(x[1]["state"], x[1]["name"]) for x in dist if x[0] >= dist[0][0] - 1}
        return {"state": d["state"], "district": d["name"], "candidates": sorted(distinct) if len(distinct) > 1 else []}
    st: list[tuple[int, str]] = []
    for s in g["states"]:
        for lang in ("en", "hi", "te"):
            for a in s.get(lang, []):
                if _contains(t, a):
                    st.append((len(_norm(a)), s["name"]))
    if st:
        st.sort(reverse=True)
        return {"state": st[0][1], "district": None, "candidates": []}
    return {"state": None, "district": None, "candidates": []}


def metro_districts(state: str | None, district: str | None) -> list[str] | None:
    if not state or not district:
        return None
    for grp in _geo().get("metro_groups", {}).values():
        if grp["state"] == state and district in grp["districts"]:
            return list(grp["districts"])
    return None


def match_geography_rank(listing_state: str | None, listing_district: str | None, state: str | None, district: str | None) -> str:
    """Geography class used by matching: district > metro > state > other."""
    if not (listing_state and state) or listing_state != state:
        return "other"
    if district and listing_district and listing_district.casefold() == district.casefold():
        return "district"
    m = metro_districts(state, district)
    if m and listing_district and listing_district in m:
        return "metro"
    return "state"
