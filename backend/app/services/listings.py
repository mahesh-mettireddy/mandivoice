"""Listings and purchase requirements: drafts, content hashes, publication, search (R-MKT-01..03, R-AGT-06.4).

Functions that write assume the caller already holds a transaction (see dbm.tx) so that an approval and its effect commit together.
"""
from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Any

from .. import clock
from .. import db as dbm
from ..domain import market as dm
from ..domain.matching import rank
from ..domain.resolve import metro_districts
from ..domain.units import DomainError, clean_text, clean_variety, hash_obj, total_paise
from . import pending
from .market import MarketService

LISTING_FIELDS = ("id", "commodity", "variety", "quantity_total_g", "ask_price_paise_per_kg", "state", "district", "available_until", "note")
REQ_FIELDS = ("id", "commodity", "variety", "quantity_required_g", "max_price_paise_per_kg", "state", "district", "needed_by")


def listing_hash(row: sqlite3.Row | dict[str, Any]) -> str:
    return hash_obj({k: row[k] for k in LISTING_FIELDS})


def req_hash(row: sqlite3.Row | dict[str, Any]) -> str:
    return hash_obj({k: row[k] for k in REQ_FIELDS})


def reference_median(conn: sqlite3.Connection, commodity: str, state: str | None, district: str | None) -> int | None:
    """Reference price from locally stored observations only (no network)."""
    svc = MarketService()
    today = clock.today_ist()
    rows = svc._rows(conn, commodity, None, today - timedelta(days=30))
    st = dm.recommend(rows, today=today, state=state, district=district, metro_districts=metro_districts(state, district))
    return st["suggested_ask_paise_per_kg"]


def listing_dict(row: sqlite3.Row, *, with_seller: sqlite3.Row | None = None) -> dict[str, Any]:
    d = {k: row[k] for k in row.keys()}
    d["total_value_paise"] = total_paise(d["quantity_available_g"], d["ask_price_paise_per_kg"]) if d.get("ask_price_paise_per_kg") else None
    d["draft_hash"] = listing_hash(row)
    return d


def upsert_draft(conn: sqlite3.Connection, user_id: str, *, listing_id: str | None, commodity: str | None, variety: str | None,
                 quantity_g: int | None, ask_price_paise_per_kg: int | None, state: str | None, district: str | None, note: str | None = None) -> dict[str, Any]:
    if listing_id:
        row = conn.execute("SELECT * FROM listings WHERE id=? AND seller_id=?", (listing_id, user_id)).fetchone()
        if not row:
            raise DomainError("NOT_FOUND", "listing not found")
        if row["status"] != "DRAFT":
            raise DomainError("INVALID_STATE", "published listings cannot be edited; close it and create a new one")
        sets = {"commodity": commodity or row["commodity"], "variety": clean_variety(variety) if variety is not None else row["variety"],
                "state": state if state is not None else row["state"], "district": district if district is not None else row["district"],
                "ask_price_paise_per_kg": ask_price_paise_per_kg if ask_price_paise_per_kg is not None else row["ask_price_paise_per_kg"],
                "note": clean_text(note, 200) if note is not None else row["note"]}
        total = quantity_g or row["quantity_total_g"]
        conn.execute("UPDATE listings SET commodity=?, variety=?, state=?, district=?, ask_price_paise_per_kg=?, note=?, quantity_total_g=?, quantity_available_g=? WHERE id=?",
                     (sets["commodity"], sets["variety"], sets["state"], sets["district"], sets["ask_price_paise_per_kg"], sets["note"], total, total, listing_id))
        lid = listing_id
    else:
        if not commodity:
            raise DomainError("PRECONDITION_FAILED", "crop is required")
        if not quantity_g:
            raise DomainError("PRECONDITION_FAILED", "quantity is required")
        lid = dbm.new_id()
        conn.execute("INSERT INTO listings(id, seller_id, commodity, variety, quantity_total_g, quantity_available_g, ask_price_paise_per_kg, state, district, status, note, created_at)"
                     " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                     (lid, user_id, commodity, clean_variety(variety), quantity_g, quantity_g, ask_price_paise_per_kg, state, district, "DRAFT", clean_text(note or "", 200) or None, clock.iso()))
    pending.supersede_for(conn, "listing", lid)
    dbm.audit(conn, user_id, "listing.draft", "listing", lid)
    row = conn.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
    out = listing_dict(row)
    out["missing_fields"] = [] if row["ask_price_paise_per_kg"] else ["ask_price"]
    ref = reference_median(conn, row["commodity"], row["state"], row["district"])
    out["reference_paise_per_kg"] = ref
    out["price_warning"] = dm.check_price_band(row["ask_price_paise_per_kg"], ref) if row["ask_price_paise_per_kg"] else None
    return out


def publish_listing(conn: sqlite3.Connection, user_id: str, listing_id: str, ref_hash: str | None, ack: bool) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM listings WHERE id=? AND seller_id=?", (listing_id, user_id)).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "listing not found")
    if row["status"] != "DRAFT":
        raise DomainError("INVALID_STATE", "listing is not a draft")
    if not row["ask_price_paise_per_kg"]:
        raise DomainError("PRECONDITION_FAILED", "price is required before publishing")
    if ref_hash and listing_hash(row) != ref_hash:
        raise DomainError("TERMS_CHANGED", "the listing changed after it was shown")
    ref = reference_median(conn, row["commodity"], row["state"], row["district"])
    warn = dm.check_price_band(row["ask_price_paise_per_kg"], ref)
    if warn and warn["code"] == "out_of_band" and not ack:
        raise DomainError("PRECONDITION_FAILED", "price warning must be acknowledged", needs_ack=True)
    until = (clock.today_ist() + timedelta(days=7)).isoformat()
    conn.execute("UPDATE listings SET status='PUBLISHED', published_at=?, available_until=? WHERE id=?", (clock.iso(), until, listing_id))
    dbm.audit(conn, user_id, "listing.publish", "listing", listing_id)
    return listing_dict(conn.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone())


def _expired_clause() -> str:
    return "available_until >= ?"


def search_sellers(conn: sqlite3.Connection, user_id: str, *, commodity: str, state: str | None, district: str | None,
                   min_quantity_g: int | None, max_price_paise_per_kg: int | None, limit: int = 20) -> list[dict[str, Any]]:
    today = clock.today_ist().isoformat()
    rows = conn.execute(
        "SELECT l.*, u.handle AS seller_handle, u.display_name AS seller_name FROM listings l JOIN users u ON u.id=l.seller_id "
        "WHERE l.status='PUBLISHED' AND l.commodity=? AND l.available_until >= ? AND l.quantity_available_g > 0 AND l.seller_id <> ?",
        (commodity, today, user_id)).fetchall()
    need = {"commodity": commodity, "quantity_g": min_quantity_g, "max_price_paise_per_kg": max_price_paise_per_kg, "state": state, "district": district}
    ranked = rank([dict(r) for r in rows], need)[:limit]
    return [{"listing_id": r["id"], "seller_handle": r["seller_handle"], "seller_display_name": r["seller_name"], "commodity": r["commodity"],
             "variety": r["variety"], "district": r["district"], "state": r["state"], "available_g": r["quantity_available_g"],
             "ask_price_paise_per_kg": r["ask_price_paise_per_kg"], "published_at": r["published_at"], "expires_at": r["available_until"],
             "score": r["score"], "reasons": r["reasons"]} for r in ranked]


def own_published_match_count(conn: sqlite3.Connection, user_id: str, commodity: str) -> int:
    today = clock.today_ist().isoformat()
    return conn.execute("SELECT COUNT(*) FROM listings WHERE status='PUBLISHED' AND commodity=? AND available_until>=? AND quantity_available_g>0 AND seller_id=?",
                        (commodity, today, user_id)).fetchone()[0]


def close_listing(conn: sqlite3.Connection, user_id: str, listing_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM listings WHERE id=? AND seller_id=?", (listing_id, user_id)).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "listing not found")
    if row["status"] not in ("DRAFT", "PUBLISHED"):
        raise DomainError("INVALID_STATE", "listing is already closed")
    conn.execute("UPDATE listings SET status='CLOSED' WHERE id=?", (listing_id,))
    conn.execute("UPDATE offers SET status='EXPIRED' WHERE listing_id=? AND status='OPEN'", (listing_id,))
    for t in conn.execute("SELECT id, offer_id FROM trades WHERE listing_id=? AND status='PENDING'", (listing_id,)).fetchall():
        conn.execute("UPDATE trades SET status='CANCELLED', cancel_reason='INVENTORY_UNAVAILABLE' WHERE id=?", (t["id"],))
        conn.execute("UPDATE offers SET status='EXPIRED' WHERE id=?", (t["offer_id"],))
    pending.supersede_for(conn, "listing", listing_id)
    dbm.audit(conn, user_id, "listing.close", "listing", listing_id)
    return {"id": listing_id, "status": "CLOSED"}


# ---------- purchase requirements ----------
def upsert_requirement(conn: sqlite3.Connection, user_id: str, *, requirement_id: str | None, commodity: str | None, variety: str | None,
                       quantity_g: int | None, max_price_paise_per_kg: int | None, state: str | None, district: str | None) -> dict[str, Any]:
    if requirement_id:
        row = conn.execute("SELECT * FROM requirements WHERE id=? AND buyer_id=?", (requirement_id, user_id)).fetchone()
        if not row:
            raise DomainError("NOT_FOUND", "requirement not found")
        if row["status"] != "DRAFT":
            raise DomainError("INVALID_STATE", "published needs cannot be edited")
        conn.execute("UPDATE requirements SET commodity=?, variety=?, quantity_required_g=?, max_price_paise_per_kg=?, state=?, district=? WHERE id=?",
                     (commodity or row["commodity"], clean_variety(variety) if variety is not None else row["variety"], quantity_g or row["quantity_required_g"],
                      max_price_paise_per_kg if max_price_paise_per_kg is not None else row["max_price_paise_per_kg"],
                      state if state is not None else row["state"], district if district is not None else row["district"], requirement_id))
        rid = requirement_id
    else:
        if not commodity or not quantity_g:
            raise DomainError("PRECONDITION_FAILED", "crop and quantity are required")
        rid = dbm.new_id()
        conn.execute("INSERT INTO requirements(id, buyer_id, commodity, variety, quantity_required_g, max_price_paise_per_kg, state, district, status, created_at)"
                     " VALUES(?,?,?,?,?,?,?,?,?,?)", (rid, user_id, commodity, clean_variety(variety), quantity_g, max_price_paise_per_kg, state, district, "DRAFT", clock.iso()))
    pending.supersede_for(conn, "requirement", rid)
    dbm.audit(conn, user_id, "requirement.draft", "requirement", rid)
    row = conn.execute("SELECT * FROM requirements WHERE id=?", (rid,)).fetchone()
    return {**{k: row[k] for k in row.keys()}, "draft_hash": req_hash(row)}


def publish_requirement(conn: sqlite3.Connection, user_id: str, requirement_id: str, ref_hash: str | None) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM requirements WHERE id=? AND buyer_id=?", (requirement_id, user_id)).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "requirement not found")
    if row["status"] != "DRAFT":
        raise DomainError("INVALID_STATE", "requirement is not a draft")
    if ref_hash and req_hash(row) != ref_hash:
        raise DomainError("TERMS_CHANGED", "the need changed after it was shown")
    until = (clock.today_ist() + timedelta(days=7)).isoformat()
    conn.execute("UPDATE requirements SET status='PUBLISHED', published_at=?, needed_by=? WHERE id=?", (clock.iso(), until, requirement_id))
    dbm.audit(conn, user_id, "requirement.publish", "requirement", requirement_id)
    row = conn.execute("SELECT * FROM requirements WHERE id=?", (requirement_id,)).fetchone()
    return {**{k: row[k] for k in row.keys()}, "draft_hash": req_hash(row)}


def search_buyers(conn: sqlite3.Connection, user_id: str, *, commodity: str, state: str | None, limit: int = 20) -> list[dict[str, Any]]:
    today = clock.today_ist().isoformat()
    q = ("SELECT r.*, u.handle AS buyer_handle, u.display_name AS buyer_name FROM requirements r JOIN users u ON u.id=r.buyer_id "
         "WHERE r.status='PUBLISHED' AND r.commodity=? AND r.needed_by >= ? AND r.buyer_id <> ?")
    args: list[Any] = [commodity, today, user_id]
    if state:
        q += " AND r.state=?"
        args.append(state)
    return [{"requirement_id": r["id"], "buyer_handle": r["buyer_handle"], "buyer_display_name": r["buyer_name"], "commodity": r["commodity"],
             "quantity_required_g": r["quantity_required_g"], "max_price_paise_per_kg": r["max_price_paise_per_kg"], "district": r["district"], "state": r["state"]}
            for r in conn.execute(q + " ORDER BY r.published_at LIMIT ?", (*args, limit))]


pending.REF_HASH["publish_listing"] = lambda c, a: (lambda r: listing_hash(r) if r else None)(c.execute("SELECT * FROM listings WHERE id=?", (a["listing_id"],)).fetchone())
pending.REF_HASH["publish_requirement"] = lambda c, a: (lambda r: req_hash(r) if r else None)(c.execute("SELECT * FROM requirements WHERE id=?", (a["requirement_id"],)).fetchone())
