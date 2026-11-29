"""Market tools: the only tools visitors may call (R-AUTH-03)."""
from __future__ import annotations

import sqlite3
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..domain.resolve import _commodities, _geo, resolve_commodity, resolve_place
from ..domain.units import DomainError
from ..services.market import MarketService
from .registry import Caller, Tool, register

market_service = MarketService()


class GetPricesIn(BaseModel):
    commodity: str = Field(min_length=2, max_length=60)
    state: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=40)
    market: str | None = Field(default=None, max_length=60)
    variety: str | None = Field(default=None, max_length=30)


def get_market_prices(conn: sqlite3.Connection, caller: Caller, a: GetPricesIn) -> dict[str, Any]:
    canon = {r[0] for r in conn.execute("SELECT name FROM commodity_names")} | {e["name"] for e in _commodities()}
    if a.commodity not in canon:  # arguments are canonicalized before use (R-AGT-03.4)
        cand = resolve_commodity(a.commodity, conn)
        if not cand:
            raise DomainError("COMMODITY_UNKNOWN", "commodity not recognised")
        a.commodity = cand[0]["name"]
    states = {s["name"] for s in _geo()["states"]} | {r[0] for r in conn.execute("SELECT DISTINCT state FROM district_names")}
    if a.state and a.state not in states:
        raise DomainError("PLACE_AMBIGUOUS", "state not recognised")
    return market_service.get_prices(conn, commodity=a.commodity, state=a.state, district=a.district, market=a.market, variety=a.variety)


class SearchMarketsIn(BaseModel):
    query: str = Field(min_length=1, max_length=80)
    kind: Literal["commodity", "district", "state"] = "commodity"


def search_markets(conn: sqlite3.Connection, caller: Caller, a: SearchMarketsIn) -> dict[str, Any]:
    if a.kind == "commodity":
        return {"matches": [{"canonical_name": c["name"], "kind": "commodity", "score": c["score"]} for c in resolve_commodity(a.query, conn)]}
    p = resolve_place(a.query, conn)
    return {"matches": [{"canonical_name": p["district"] or p["state"], "kind": "district" if p["district"] else "state", "state": p["state"], "score": 1.0}] if (p["district"] or p["state"]) else []}


register(Tool("get_market_prices", "READ", "visitor", GetPricesIn, get_market_prices, "Reported market prices with provenance"))
register(Tool("search_markets", "READ", "visitor", SearchMarketsIn, search_markets, "Resolve commodity or place names"))
