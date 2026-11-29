"""Per-action argument builders (code, not model) and slot bookkeeping. Arguments are grounded by construction:
they come only from this utterance's role-tagged mentions, earlier grounded slots, or tool results (R-AGT-05.2)."""
from __future__ import annotations

import sqlite3
from typing import Any, Callable

from ..tools.registry import Caller
from .state import Facts


class NeedsInput(Exception):
    def __init__(self, slot: str, **params: Any):
        super().__init__(slot)
        self.slot, self.params = slot, params


def _common(f: Facts) -> None:
    if f.commodity_options:
        raise NeedsInput("commodity_choice", options=f.commodity_options)
    if not f.slots.get("commodity"):
        raise NeedsInput("commodity")


def build_get_market_prices(conn: sqlite3.Connection, caller: Caller, f: Facts) -> dict[str, Any]:
    _common(f)
    s = f.slots
    return {"commodity": s["commodity"], "state": s.get("state"), "district": s.get("district")}


def build_search_markets(conn: sqlite3.Connection, caller: Caller, f: Facts) -> dict[str, Any]:
    return {"query": f.text[:80], "kind": "commodity"}


BUILDERS: dict[str, Callable[[sqlite3.Connection, Caller, Facts], dict[str, Any]]] = {
    "get_market_prices": build_get_market_prices,
    "search_markets": build_search_markets,
}


# Actions that are legal only when an id-bearing state exists (filled per slice, design §4.4)
STATE_CONDITIONS: dict[str, Callable[[Facts], bool]] = {}


def after(action: str, result: dict[str, Any], f: Facts) -> None:
    """Update working memory from a successful tool result (stored values only)."""
    if action == "get_market_prices":
        st = result.get("stats", {})
        f.slots["last_median"] = st.get("suggested_ask_paise_per_kg")


def compose_result(action: str, result: dict[str, Any], f: Facts, caller: Caller, lang: str) -> list[Any]:
    from . import composer

    if action == "get_market_prices":
        return composer.market_reply(result, lang, result["commodity"])
    return []


def missing_slot(goal: str | None, f: Facts, caller: Caller) -> NeedsInput | None:
    """The next missing required slot for a goal, asked one at a time (R-AGT-08.1)."""
    s = f.slots
    try:
        if goal in ("price", "sell", "buy", None):
            _common(f)
        if goal == "sell" and caller.authenticated:
            if not s.get("quantity_g"):
                raise NeedsInput("quantity")
            if s.get("price_value") and not s.get("price_paise_per_kg"):
                raise NeedsInput("price_unit", value=s["price_value"])
            if not s.get("price_paise_per_kg"):
                raise NeedsInput("price")
        if goal == "buy" and caller.authenticated and not s.get("quantity_g"):
            raise NeedsInput("quantity")
    except NeedsInput as n:
        return n
    return None
