"""Marketplace tools: contracts, preconditions, authorization and side effects live in the services they adapt (design §7)."""
from __future__ import annotations

import sqlite3
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from .. import db as dbm
from ..domain.matching import rank
from ..domain.units import DomainError, price_to_paise_per_kg, quantity_to_grams, total_paise
from ..services import listings, offers, trades
from .registry import Caller, Tool, register

Unit = Literal["kg", "quintal", "tonne"]


class Qty(BaseModel):
    value: Decimal = Field(gt=0, le=Decimal("1000000"))
    unit: Unit


class Price(BaseModel):
    value: Decimal = Field(gt=0, le=Decimal("10000000"))
    per: Unit


def _g(q: Qty | None) -> int | None:
    return quantity_to_grams(q.value, q.unit) if q else None


def _p(p: Price | None) -> int | None:
    return price_to_paise_per_kg(p.value, p.per) if p else None


def _uid(c: Caller) -> str:
    assert c.user_id
    return c.user_id


# ---- listings and requirements ----
class CreateListingIn(BaseModel):
    listing_id: str | None = None
    commodity: str | None = Field(default=None, max_length=60)
    variety: str | None = Field(default=None, max_length=30)
    quantity: Qty | None = None
    ask_price: Price | None = None
    state: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=200)


def create_listing(conn: sqlite3.Connection, c: Caller, a: CreateListingIn) -> dict[str, Any]:
    with dbm.atomic(conn):
        return listings.upsert_draft(conn, _uid(c), listing_id=a.listing_id, commodity=a.commodity, variety=a.variety, quantity_g=_g(a.quantity),
                                     ask_price_paise_per_kg=_p(a.ask_price), state=a.state or c.state if not a.listing_id else a.state,
                                     district=a.district or c.district if not a.listing_id else a.district, note=a.note)


class ListingRefIn(BaseModel):
    listing_id: str
    acknowledge_price_warning: bool = False


def publish_listing(conn: sqlite3.Connection, c: Caller, a: ListingRefIn) -> dict[str, Any]:
    return listings.publish_listing(conn, _uid(c), a.listing_id, None, a.acknowledge_price_warning)


class CreateRequirementIn(BaseModel):
    requirement_id: str | None = None
    commodity: str | None = Field(default=None, max_length=60)
    variety: str | None = Field(default=None, max_length=30)
    quantity: Qty | None = None
    max_price: Price | None = None
    state: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=40)


def create_requirement(conn: sqlite3.Connection, c: Caller, a: CreateRequirementIn) -> dict[str, Any]:
    with dbm.atomic(conn):
        return listings.upsert_requirement(conn, _uid(c), requirement_id=a.requirement_id, commodity=a.commodity, variety=a.variety, quantity_g=_g(a.quantity),
                                           max_price_paise_per_kg=_p(a.max_price), state=a.state or c.state, district=a.district or c.district)


class RequirementRefIn(BaseModel):
    requirement_id: str


def publish_requirement(conn: sqlite3.Connection, c: Caller, a: RequirementRefIn) -> dict[str, Any]:
    return listings.publish_requirement(conn, _uid(c), a.requirement_id, None)


class SearchSellersIn(BaseModel):
    commodity: str = Field(max_length=60)
    state: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=40)
    min_quantity: Qty | None = None
    max_price: Price | None = None
    limit: int = Field(default=10, ge=1, le=20)


def search_sellers(conn: sqlite3.Connection, c: Caller, a: SearchSellersIn) -> dict[str, Any]:
    cands = listings.search_sellers(conn, _uid(c), commodity=a.commodity, state=a.state, district=a.district, min_quantity_g=_g(a.min_quantity),
                                    max_price_paise_per_kg=_p(a.max_price), limit=a.limit)
    own = listings.own_published_match_count(conn, _uid(c), a.commodity)
    return {"candidates": cands, "only_own_match": (not cands and own > 0)}


class SearchBuyersIn(BaseModel):
    commodity: str = Field(max_length=60)
    state: str | None = Field(default=None, max_length=40)


def search_buyers(conn: sqlite3.Connection, c: Caller, a: SearchBuyersIn) -> dict[str, Any]:
    return {"candidates": listings.search_buyers(conn, _uid(c), commodity=a.commodity, state=a.state)}


class RankIn(BaseModel):
    commodity: str
    candidate_ids: list[str] = Field(max_length=20)
    quantity: Qty | None = None
    max_price: Price | None = None
    state: str | None = None
    district: str | None = None


def rank_matches(conn: sqlite3.Connection, c: Caller, a: RankIn) -> dict[str, Any]:
    rows = []
    for lid in a.candidate_ids:
        r = conn.execute("SELECT * FROM listings WHERE id=? AND status='PUBLISHED' AND seller_id<>?", (lid, _uid(c))).fetchone()
        if r:
            rows.append(dict(r))
    need = {"commodity": a.commodity, "quantity_g": _g(a.quantity), "max_price_paise_per_kg": _p(a.max_price), "state": a.state, "district": a.district}
    return {"ranked": [{"id": r["id"], "score": r["score"], "reasons": r["reasons"]} for r in rank(rows, need)]}


class RevenueIn(BaseModel):
    quantity: Qty
    price: Price


def calculate_revenue(conn: sqlite3.Connection, c: Caller, a: RevenueIn) -> dict[str, Any]:
    g, p = quantity_to_grams(a.quantity.value, a.quantity.unit), price_to_paise_per_kg(a.price.value, a.price.per)
    return {"quantity_g": g, "price_paise_per_kg": p, "total_paise": total_paise(g, p)}


# ---- offers ----
class DraftOfferIn(BaseModel):
    listing_id: str | None = None
    quantity: Qty | None = None
    price: Price | None = None
    parent_offer_id: str | None = None


def draft_offer(conn: sqlite3.Connection, c: Caller, a: DraftOfferIn) -> dict[str, Any]:
    with dbm.atomic(conn):
        return offers.draft_offer(conn, _uid(c), listing_id=a.listing_id, quantity_g=_g(a.quantity), price_paise_per_kg=_p(a.price), parent_offer_id=a.parent_offer_id)


class OfferRefIn(BaseModel):
    offer_id: str


def submit_offer(conn: sqlite3.Connection, c: Caller, a: OfferRefIn) -> dict[str, Any]:
    return offers.submit_offer(conn, _uid(c), a.offer_id, None)


class PrepareTradeIn(BaseModel):
    offer_id: str
    share_contact: bool = False
    shown_phone_hash: str | None = None


def prepare_trade(conn: sqlite3.Connection, c: Caller, a: PrepareTradeIn) -> dict[str, Any]:
    return trades.prepare_trade(conn, _uid(c), a.offer_id, None, a.share_contact, a.shown_phone_hash)


class TradeRefIn(BaseModel):
    trade_id: str
    reason: str | None = Field(default=None, max_length=60)


def cancel_pending_trade(conn: sqlite3.Connection, c: Caller, a: TradeRefIn) -> dict[str, Any]:
    return trades.cancel_trade(conn, _uid(c), a.trade_id)


def commit_trade(conn: sqlite3.Connection, c: Caller, a: TradeRefIn) -> dict[str, Any]:
    raise DomainError("FORBIDDEN", "commit_trade is system-only")  # registered as SYSTEM; never reachable through run_tool


def generate_receipt(conn: sqlite3.Connection, c: Caller, a: TradeRefIn) -> dict[str, Any]:
    r = conn.execute("SELECT id FROM receipts WHERE trade_id=?", (a.trade_id,)).fetchone()
    if not r:
        raise DomainError("NOT_FOUND", "no receipt for this trade")
    return trades.receipt_view(conn, _uid(c), r["id"])


class HistoryIn(BaseModel):
    commodity: str | None = None
    counterparty_name: str | None = Field(default=None, max_length=40)
    status: str | None = None
    limit: int = Field(default=20, ge=1, le=50)


def get_trade_history(conn: sqlite3.Connection, c: Caller, a: HistoryIn) -> dict[str, Any]:
    return {"trades": trades.history(conn, _uid(c), commodity=a.commodity, status=a.status, counterparty=a.counterparty_name, limit=a.limit)}


class CloseIn(BaseModel):
    posting_id: str
    kind: Literal["listing", "requirement"] = "listing"


def close_posting(conn: sqlite3.Connection, c: Caller, a: CloseIn) -> dict[str, Any]:
    if a.kind == "listing":
        return listings.close_listing(conn, _uid(c), a.posting_id)
    conn.execute("UPDATE requirements SET status='CLOSED' WHERE id=? AND buyer_id=?", (a.posting_id, _uid(c)))
    return {"id": a.posting_id, "status": "CLOSED"}


for _t in [
    Tool("create_listing", "DRAFT", "user", CreateListingIn, create_listing, "Create or update a draft listing"),
    Tool("publish_listing", "GATED", "user", ListingRefIn, publish_listing, "Publish a complete draft listing"),
    Tool("create_purchase_requirement", "DRAFT", "user", CreateRequirementIn, create_requirement, "Create or update a draft buying need"),
    Tool("publish_requirement", "GATED", "user", RequirementRefIn, publish_requirement, "Publish a buying need"),
    Tool("search_sellers", "READ", "user", SearchSellersIn, search_sellers, "Find published listings"),
    Tool("search_buyers", "READ", "user", SearchBuyersIn, search_buyers, "Find published buying needs"),
    Tool("rank_matches", "READ", "user", RankIn, rank_matches, "Deterministic match scoring"),
    Tool("calculate_revenue", "READ", "user", RevenueIn, calculate_revenue, "Exact quantity x price"),
    Tool("draft_offer", "DRAFT", "user", DraftOfferIn, draft_offer, "Private offer draft"),
    Tool("submit_offer", "GATED", "user", OfferRefIn, submit_offer, "Send an offer"),
    Tool("submit_counteroffer", "GATED", "user", OfferRefIn, submit_offer, "Send a counter offer"),
    Tool("prepare_trade", "GATED", "user", PrepareTradeIn, prepare_trade, "Accept an offer and prepare the trade"),
    Tool("commit_trade", "SYSTEM", "user", TradeRefIn, commit_trade, "Atomic commit (approval service only)"),
    Tool("cancel_pending_trade", "GATED", "user", TradeRefIn, cancel_pending_trade, "Cancel a pending trade"),
    Tool("generate_receipt", "READ", "user", TradeRefIn, generate_receipt, "Stored receipt"),
    Tool("get_trade_history", "READ", "user", HistoryIn, get_trade_history, "Completed deals"),
    Tool("close_posting", "GATED", "user", CloseIn, close_posting, "Close a listing or buying need"),
]:
    register(_t)
