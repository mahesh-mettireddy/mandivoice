"""Offers and counteroffers: private drafts, immutable submitted versions, inbox (R-NEG-01, R-NEG-02)."""
from __future__ import annotations

import sqlite3
from typing import Any

from .. import clock
from .. import db as dbm
from ..config import settings
from ..domain.units import DomainError, hash_obj, total_paise
from . import pending
from .listings import reference_median

MAX_VERSIONS = 10
OFFER_HASH_FIELDS = ("id", "listing_id", "from_user_id", "to_user_id", "quantity_g", "price_paise_per_kg", "parent_offer_id", "version")


def offer_hash(row: sqlite3.Row | dict[str, Any]) -> str:
    return hash_obj({k: row[k] for k in OFFER_HASH_FIELDS})


def offer_view(conn: sqlite3.Connection, row: sqlite3.Row, me: str | None = None) -> dict[str, Any]:
    d = {k: row[k] for k in row.keys()}
    d["total_paise"] = total_paise(row["quantity_g"], row["price_paise_per_kg"])
    d["draft_hash"] = offer_hash(row)
    for side in ("from", "to"):
        u = conn.execute("SELECT handle, display_name, district, state FROM users WHERE id=?", (row[f"{side}_user_id"],)).fetchone()
        d[f"{side}_handle"], d[f"{side}_name"] = u["handle"], u["display_name"]
    l = conn.execute("SELECT commodity, variety, seller_id, district, state, ask_price_paise_per_kg, quantity_available_g, status FROM listings WHERE id=?", (row["listing_id"],)).fetchone()
    d["listing"] = {k: l[k] for k in l.keys()} if l else None
    d["is_mine_to_answer"] = bool(me and row["to_user_id"] == me and row["status"] == "OPEN")
    return d


def sweep(conn: sqlite3.Connection, row: sqlite3.Row) -> sqlite3.Row:
    """Expiry is a query predicate; persist it when an expired OPEN offer is touched."""
    if row["status"] == "OPEN" and row["expires_at"] and row["expires_at"] < clock.iso():
        conn.execute("UPDATE offers SET status='EXPIRED' WHERE id=?", (row["id"],))
        return conn.execute("SELECT * FROM offers WHERE id=?", (row["id"],)).fetchone()
    return row


def _listing_ok(conn: sqlite3.Connection, listing_id: str, qty_g: int) -> sqlite3.Row:
    l = conn.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
    if not l or l["status"] != "PUBLISHED" or (l["available_until"] and l["available_until"] < clock.today_ist().isoformat()):
        raise DomainError("INVALID_STATE", "that listing is not open")
    if qty_g > l["quantity_available_g"]:
        raise DomainError("INVENTORY_UNAVAILABLE", "quantity is more than is available")
    return l


def draft_offer(conn: sqlite3.Connection, user_id: str, *, listing_id: str | None, quantity_g: int | None, price_paise_per_kg: int | None,
                parent_offer_id: str | None) -> dict[str, Any]:
    basis = "given"
    if parent_offer_id:
        parent = conn.execute("SELECT * FROM offers WHERE id=?", (parent_offer_id,)).fetchone()
        if not parent:
            raise DomainError("NOT_FOUND", "offer not found")
        parent = sweep(conn, parent)
        if parent["to_user_id"] != user_id:
            raise DomainError("FORBIDDEN", "only the person who received the offer can answer it")
        if parent["status"] not in ("OPEN", "ACCEPTED"):
            raise DomainError("INVALID_STATE", "that offer is no longer open")
        if parent["version"] >= MAX_VERSIONS:
            raise DomainError("ROUND_LIMIT", "too many rounds; please decide")
        listing_id, frm, to, version = parent["listing_id"], user_id, parent["from_user_id"], parent["version"] + 1
        quantity_g = quantity_g or parent["quantity_g"]
        price_paise_per_kg = price_paise_per_kg or parent["price_paise_per_kg"]
    else:
        if not listing_id:
            raise DomainError("PRECONDITION_FAILED", "listing is required")
        l0 = conn.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
        if not l0:
            raise DomainError("NOT_FOUND", "listing not found")
        if l0["seller_id"] == user_id:
            raise DomainError("SELF_TRADE", "you cannot make an offer on your own listing")
        quantity_g = quantity_g or l0["quantity_available_g"]
        if price_paise_per_kg is None:
            ref = reference_median(conn, l0["commodity"], l0["state"], l0["district"])
            ask = l0["ask_price_paise_per_kg"]
            price_paise_per_kg, basis = ((ref + ask) // 2, "midpoint of market price and ask") if (ref and ask) else (ask, "ask price")
        frm, to, version, parent_offer_id = user_id, l0["seller_id"], 1, None
    _listing_ok(conn, listing_id, quantity_g)
    existing = None if parent_offer_id else conn.execute("SELECT id FROM offers WHERE listing_id=? AND from_user_id=? AND status='DRAFT' AND parent_offer_id IS NULL", (listing_id, user_id)).fetchone()
    if existing:
        oid = existing["id"]
        conn.execute("UPDATE offers SET quantity_g=?, price_paise_per_kg=? WHERE id=?", (quantity_g, price_paise_per_kg, oid))
    else:
        oid = dbm.new_id()
        conn.execute("INSERT INTO offers(id, listing_id, from_user_id, to_user_id, quantity_g, price_paise_per_kg, status, parent_offer_id, version, created_at)"
                     " VALUES(?,?,?,?,?,?,?,?,?,?)", (oid, listing_id, frm, to, quantity_g, price_paise_per_kg, "DRAFT", parent_offer_id, version, clock.iso()))
    pending.supersede_for(conn, "offer", oid)
    dbm.audit(conn, user_id, "offer.draft", "offer", oid)
    v = offer_view(conn, conn.execute("SELECT * FROM offers WHERE id=?", (oid,)).fetchone(), user_id)
    v["basis"] = basis
    return v


def submit_offer(conn: sqlite3.Connection, user_id: str, offer_id: str, ref_hash: str | None) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM offers WHERE id=? AND from_user_id=?", (offer_id, user_id)).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "offer not found")
    if row["status"] != "DRAFT":
        raise DomainError("INVALID_STATE", "offer is not a draft")
    if ref_hash and offer_hash(row) != ref_hash:
        raise DomainError("TERMS_CHANGED", "the offer changed after it was shown")
    _listing_ok(conn, row["listing_id"], row["quantity_g"])
    if row["parent_offer_id"]:
        parent = sweep(conn, conn.execute("SELECT * FROM offers WHERE id=?", (row["parent_offer_id"],)).fetchone())
        if parent["to_user_id"] != user_id or parent["status"] not in ("OPEN", "ACCEPTED"):
            raise DomainError("INVALID_STATE", "that offer is no longer open")
        if parent["status"] == "ACCEPTED":  # a counter after prepare_trade cancels the pending trade in the same transaction (R-TRD-03.1)
            from . import trades
            trades.cancel_for_offer(conn, parent["id"], "TERMS_CHANGED", user_id)
        conn.execute("UPDATE offers SET status='COUNTERED' WHERE id=?", (parent["id"],))
    conn.execute("UPDATE offers SET status='OPEN', expires_at=?, created_at=? WHERE id=?", (clock.plus(hours=settings.offer_hours), clock.iso(), offer_id))
    dbm.audit(conn, user_id, "offer.submit", "offer", offer_id, {"version": row["version"]})
    return offer_view(conn, conn.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone(), user_id)


def decline(conn: sqlite3.Connection, user_id: str, offer_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM offers WHERE id=? AND to_user_id=?", (offer_id, user_id)).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "offer not found")
    row = sweep(conn, row)
    if row["status"] != "OPEN":
        raise DomainError("INVALID_STATE", "offer is not open")
    conn.execute("UPDATE offers SET status='DECLINED' WHERE id=?", (offer_id,))
    dbm.audit(conn, user_id, "offer.decline", "offer", offer_id)
    return {"id": offer_id, "status": "DECLINED"}


def withdraw(conn: sqlite3.Connection, user_id: str, offer_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM offers WHERE id=? AND from_user_id=?", (offer_id, user_id)).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "offer not found")
    row = sweep(conn, row)
    if row["status"] != "OPEN":
        raise DomainError("INVALID_STATE", "offer is not open")
    conn.execute("UPDATE offers SET status='WITHDRAWN' WHERE id=?", (offer_id,))
    dbm.audit(conn, user_id, "offer.withdraw", "offer", offer_id)
    return {"id": offer_id, "status": "WITHDRAWN"}


def chain_for(conn: sqlite3.Connection, user_id: str, offer_id: str) -> list[dict[str, Any]]:
    """Full timeline of an offer chain, visible to both parties (R-NEG-02.2)."""
    row = conn.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()
    if not row or user_id not in (row["from_user_id"], row["to_user_id"]):
        raise DomainError("NOT_FOUND", "offer not found")
    root = row
    while root["parent_offer_id"]:
        root = conn.execute("SELECT * FROM offers WHERE id=?", (root["parent_offer_id"],)).fetchone()
    chain, cur = [], root
    while cur:
        chain.append(offer_view(conn, sweep(conn, cur), user_id))
        cur = conn.execute("SELECT * FROM offers WHERE parent_offer_id=? AND status <> 'DRAFT'", (cur["id"],)).fetchone()
    return chain


def latest_open_to(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    for r in conn.execute("SELECT * FROM offers WHERE to_user_id=? AND status='OPEN' ORDER BY created_at DESC", (user_id,)):
        r = sweep(conn, r)
        if r["status"] == "OPEN":
            return r
    return None


def my_draft_offer(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM offers WHERE from_user_id=? AND status='DRAFT' ORDER BY created_at DESC LIMIT 1", (user_id,)).fetchone()


pending.REF_HASH["submit_offer"] = lambda c, a: (lambda r: offer_hash(r) if r else None)(c.execute("SELECT * FROM offers WHERE id=?", (a["offer_id"],)).fetchone())
pending.REF_HASH["submit_counteroffer"] = pending.REF_HASH["submit_offer"]
