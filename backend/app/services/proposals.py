"""Turn a gated action into a pending action plus the approval card the user must tap (R-AGT-06.1, R-UI-03.3).

Used by both the agent and the REST parity routes so that voice and cards share one approval path (R-TOOL-04.1).
"""
from __future__ import annotations

import sqlite3
from typing import Any

from .. import db as dbm
from ..domain import market as dm
from ..domain.units import DomainError, total_paise
from . import listings, offers, pending, trades

GATED_PROPOSABLE = {"publish_listing", "publish_requirement", "submit_offer", "submit_counteroffer", "prepare_trade", "cancel_pending_trade"}


def _pending_trade_hash(conn: sqlite3.Connection, args: dict[str, Any]) -> str | None:
    t = conn.execute("SELECT terms_hash, status FROM trades WHERE id=?", (args["trade_id"],)).fetchone()
    return t["terms_hash"] if t and t["status"] == "PENDING" else None


pending.REF_HASH["cancel_pending_trade"] = _pending_trade_hash


def _ref(conn: sqlite3.Connection, user_id: str, tool: str, args: dict[str, Any]) -> tuple[str, str, str]:
    if tool == "publish_listing":
        r = conn.execute("SELECT * FROM listings WHERE id=? AND seller_id=?", (args["listing_id"], user_id)).fetchone()
        if not r:
            raise DomainError("NOT_FOUND", "listing not found")
        if r["status"] != "DRAFT" or not r["ask_price_paise_per_kg"]:
            raise DomainError("PRECONDITION_FAILED", "listing is not ready to publish")
        return "listing", r["id"], listings.listing_hash(r)
    if tool == "publish_requirement":
        r = conn.execute("SELECT * FROM requirements WHERE id=? AND buyer_id=?", (args["requirement_id"], user_id)).fetchone()
        if not r:
            raise DomainError("NOT_FOUND", "requirement not found")
        return "requirement", r["id"], listings.req_hash(r)
    if tool in ("submit_offer", "submit_counteroffer"):
        r = conn.execute("SELECT * FROM offers WHERE id=? AND from_user_id=? AND status='DRAFT'", (args["offer_id"], user_id)).fetchone()
        if not r:
            raise DomainError("NOT_FOUND", "offer draft not found")
        return "offer", r["id"], offers.offer_hash(r)
    if tool == "prepare_trade":
        o = conn.execute("SELECT * FROM offers WHERE id=? AND to_user_id=?", (args["offer_id"], user_id)).fetchone()
        if not o:
            raise DomainError("NOT_FOUND", "offer not found")
        return "offer_accept", o["id"], trades.terms_hash(trades.build_terms(conn, o))
    if tool == "cancel_pending_trade":
        t = conn.execute("SELECT * FROM trades WHERE id=? AND (seller_id=? OR buyer_id=?)", (args["trade_id"], user_id, user_id)).fetchone()
        if not t:
            raise DomainError("NOT_FOUND", "trade not found")
        if t["status"] != "PENDING":
            raise DomainError("PRECONDITION_FAILED", "only a pending trade can be cancelled")
        return "trade", t["id"], t["terms_hash"]
    raise DomainError("FORBIDDEN", "not a proposable action")


def propose(conn: sqlite3.Connection, user_id: str, tool: str, args: dict[str, Any], turn_id: str | None = None) -> dict[str, Any]:
    """Create the pending action and return {pending, card}. Nothing is executed (R-AGT-06.1)."""
    if tool not in GATED_PROPOSABLE:
        raise DomainError("FORBIDDEN", "not a proposable action")
    with dbm.atomic(conn):
        ref_type, ref_id, h = _ref(conn, user_id, tool, args)
        p = pending.create(conn, user_id, tool, args, ref_type, ref_id, h, turn_id)
        return {"pending": p, "card": approval_card(conn, user_id, p["id"])}


def propose_counter(conn: sqlite3.Connection, user_id: str, parent_offer_id: str, quantity_g: int | None, price_paise: int | None, turn_id: str | None = None) -> dict[str, Any]:
    with dbm.atomic(conn):
        d = offers.draft_offer(conn, user_id, listing_id=None, quantity_g=quantity_g, price_paise_per_kg=price_paise, parent_offer_id=parent_offer_id)
        return propose(conn, user_id, "submit_counteroffer", {"offer_id": d["id"]}, turn_id)


def approval_card(conn: sqlite3.Connection, user_id: str, pending_id: str) -> dict[str, Any]:
    import json
    p = pending.get_for_user(conn, user_id, pending_id)
    args = json.loads(p["args_json"])
    tool = p["tool_name"]
    data: dict[str, Any] = {"pending_id": p["id"], "tool": tool, "args_hash": p["args_hash"], "expires_at": p["expires_at"], "status": p["status"], "warning": None, "contact": None}
    if tool == "publish_listing":
        r = conn.execute("SELECT * FROM listings WHERE id=?", (args["listing_id"],)).fetchone()
        ref = listings.reference_median(conn, r["commodity"], r["state"], r["district"])
        data["summary"] = {"kind": "listing", "commodity": r["commodity"], "variety": r["variety"], "quantity_g": r["quantity_total_g"], "price_paise_per_kg": r["ask_price_paise_per_kg"],
                           "total_paise": total_paise(r["quantity_total_g"], r["ask_price_paise_per_kg"]), "state": r["state"], "district": r["district"], "reference_paise_per_kg": ref}
        data["warning"] = dm.check_price_band(r["ask_price_paise_per_kg"], ref)
    elif tool == "publish_requirement":
        r = conn.execute("SELECT * FROM requirements WHERE id=?", (args["requirement_id"],)).fetchone()
        data["summary"] = {"kind": "requirement", "commodity": r["commodity"], "quantity_g": r["quantity_required_g"], "price_paise_per_kg": r["max_price_paise_per_kg"], "state": r["state"], "district": r["district"]}
    elif tool in ("submit_offer", "submit_counteroffer"):
        o = conn.execute("SELECT * FROM offers WHERE id=?", (args["offer_id"],)).fetchone()
        v = offers.offer_view(conn, o, user_id)
        data["summary"] = {"kind": "offer", "version": o["version"], "commodity": v["listing"]["commodity"], "quantity_g": o["quantity_g"], "price_paise_per_kg": o["price_paise_per_kg"],
                           "total_paise": v["total_paise"], "to": {"handle": v["to_handle"], "display_name": v["to_name"]}, "counter": tool == "submit_counteroffer"}
    elif tool == "prepare_trade":
        o = conn.execute("SELECT * FROM offers WHERE id=?", (args["offer_id"],)).fetchone()
        terms = trades.build_terms(conn, o)
        other = conn.execute("SELECT display_name, handle, district FROM users WHERE id=?", (o["from_user_id"],)).fetchone()
        me = conn.execute("SELECT contact_phone FROM users WHERE id=?", (user_id,)).fetchone()
        data["summary"] = {"kind": "trade", "terms": terms, "counterparty": {"handle": other["handle"], "display_name": other["display_name"], "district": other["district"]}}
        data["contact"] = {"has_phone": bool(me["contact_phone"]), "phone": me["contact_phone"], "phone_hash": trades.phone_hash(me["contact_phone"])}
    elif tool == "cancel_pending_trade":
        data["summary"] = {"kind": "cancel_trade", "trade_id": args["trade_id"]}
    else:
        data["summary"] = {"kind": tool}
    return {"type": "approval", "data": data}
