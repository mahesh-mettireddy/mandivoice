"""Trades: immutable terms, independent bilateral approval, atomic exactly-once commit, receipts, history (R-TRD-*).

All write functions assume the caller already holds a transaction (BEGIN IMMEDIATE).
Contact sharing is bound to the exact number shown on the approval card (R-TRD-11).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from .. import clock
from .. import db as dbm
from ..config import settings
from ..domain.units import DomainError, hash_obj, total_paise
from . import pending
from .offers import sweep

CLAUSE = "Pickup and payment are arranged directly by the parties. MandiVoice does not process payments."


def phone_hash(phone: str | None) -> str:
    return hashlib.sha256(phone.encode()).hexdigest() if phone else ""


def build_terms(conn: sqlite3.Connection, offer: sqlite3.Row) -> dict[str, Any]:
    l = conn.execute("SELECT * FROM listings WHERE id=?", (offer["listing_id"],)).fetchone()
    seller_id = l["seller_id"]
    buyer_id = offer["from_user_id"] if offer["from_user_id"] != seller_id else offer["to_user_id"]
    s = conn.execute("SELECT handle FROM users WHERE id=?", (seller_id,)).fetchone()
    b = conn.execute("SELECT handle FROM users WHERE id=?", (buyer_id,)).fetchone()
    return {"listing_id": l["id"], "offer_id": offer["id"], "seller_id": seller_id, "seller_handle": s["handle"], "buyer_id": buyer_id,
            "buyer_handle": b["handle"], "commodity": l["commodity"], "variety": l["variety"] or "", "quantity_g": offer["quantity_g"],
            "price_paise_per_kg": offer["price_paise_per_kg"], "total_paise": total_paise(offer["quantity_g"], offer["price_paise_per_kg"]),
            "currency": "INR", "clause": CLAUSE}


def terms_hash(terms: dict[str, Any]) -> str:
    return hash_obj(terms)  # excludes the trade id by construction (R-TRD-01.2)


def _reopen_offer(conn: sqlite3.Connection, offer_id: str) -> None:
    o = conn.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()
    if o and o["status"] == "ACCEPTED":
        conn.execute("UPDATE offers SET status=? WHERE id=?", ("OPEN" if (o["expires_at"] or "9") >= clock.iso() else "EXPIRED", offer_id))


def expire_if_needed(conn: sqlite3.Connection, t: sqlite3.Row) -> sqlite3.Row:
    if t["status"] == "PENDING" and t["expires_at"] < clock.iso():
        conn.execute("UPDATE trades SET status='EXPIRED', cancel_reason='EXPIRED' WHERE id=?", (t["id"],))
        _reopen_offer(conn, t["offer_id"])
        return conn.execute("SELECT * FROM trades WHERE id=?", (t["id"],)).fetchone()
    return t


def cancel_for_offer(conn: sqlite3.Connection, offer_id: str, reason: str, actor: str | None) -> None:
    t = conn.execute("SELECT * FROM trades WHERE offer_id=? AND status='PENDING'", (offer_id,)).fetchone()
    if t:
        conn.execute("UPDATE trades SET status='CANCELLED', cancel_reason=? WHERE id=?", (reason, t["id"]))
        dbm.audit(conn, actor, "trade.cancel", "trade", t["id"], {"reason": reason})
        if reason != "TERMS_CHANGED":
            _reopen_offer(conn, offer_id)


def _consent(conn: sqlite3.Connection, user_id: str, share: bool, shown_hash: str | None) -> tuple[int, str | None]:
    if not share:
        return 0, None
    me = conn.execute("SELECT contact_phone FROM users WHERE id=?", (user_id,)).fetchone()
    phone = me["contact_phone"]
    if not phone:
        raise DomainError("PRECONDITION_FAILED", "save a phone number in your profile first")
    if (shown_hash or "") != phone_hash(phone):  # stale consent is rejected (R-TRD-11.2)
        raise DomainError("CONTACT_CHANGED", "your phone number changed after the card was shown", current_phone=phone, current_hash=phone_hash(phone))
    return 1, phone


def prepare_trade(conn: sqlite3.Connection, user_id: str, offer_id: str, ref_hash: str | None, share_contact: bool, shown_phone_hash: str | None) -> dict[str, Any]:
    offer = conn.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()
    if not offer:
        raise DomainError("NOT_FOUND", "offer not found")
    if offer["to_user_id"] != user_id:
        raise DomainError("FORBIDDEN", "only the person who received the offer can accept it")
    offer = sweep(conn, offer)
    if offer["status"] != "OPEN":
        raise DomainError("INVALID_STATE", "that offer is not open")
    if offer["from_user_id"] == offer["to_user_id"]:
        raise DomainError("SELF_TRADE", "you cannot trade with yourself")
    l = conn.execute("SELECT * FROM listings WHERE id=?", (offer["listing_id"],)).fetchone()
    if not l or l["status"] != "PUBLISHED" or l["available_until"] < clock.today_ist().isoformat() or l["quantity_available_g"] < offer["quantity_g"]:
        raise DomainError("INVENTORY_UNAVAILABLE", "that quantity is no longer available")
    terms = build_terms(conn, offer)
    h = terms_hash(terms)
    if ref_hash and ref_hash != h:
        raise DomainError("TERMS_CHANGED", "the terms changed after they were shown")
    share, phone = _consent(conn, user_id, share_contact, shown_phone_hash)
    tid = dbm.new_id()
    try:
        conn.execute("INSERT INTO trades(id, listing_id, offer_id, seller_id, buyer_id, terms_json, terms_hash, status, created_at, expires_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (tid, l["id"], offer_id, terms["seller_id"], terms["buyer_id"], json.dumps(terms, sort_keys=True), h, "PENDING", clock.iso(), clock.plus(hours=settings.trade_hours)))
    except sqlite3.IntegrityError as e:
        raise DomainError("INVALID_STATE", "a trade for this offer is already pending") from e
    conn.execute("UPDATE offers SET status='ACCEPTED' WHERE id=?", (offer_id,))
    conn.execute("INSERT INTO trade_approvals(id, trade_id, user_id, terms_hash, share_contact, shared_phone, decided_at) VALUES(?,?,?,?,?,?,?)",
                 (dbm.new_id(), tid, user_id, h, share, phone, clock.iso()))
    dbm.audit(conn, user_id, "trade.prepare", "trade", tid, {"shared_contact": bool(share)})
    return trade_view(conn, user_id, tid)


def approve_trade(conn: sqlite3.Connection, user_id: str, trade_id: str, th: str, share_contact: bool, shown_phone_hash: str | None) -> dict[str, Any]:
    t = conn.execute("SELECT * FROM trades WHERE id=? AND (seller_id=? OR buyer_id=?)", (trade_id, user_id, user_id)).fetchone()
    if not t:
        raise DomainError("NOT_FOUND", "trade not found")
    t = expire_if_needed(conn, t)
    mine = conn.execute("SELECT 1 FROM trade_approvals WHERE trade_id=? AND user_id=?", (trade_id, user_id)).fetchone()
    if mine:  # repeated request converges on the same state (R-TRD-05.2)
        return trade_view(conn, user_id, trade_id)
    if t["status"] != "PENDING":
        raise DomainError("INVALID_STATE", f"trade is {t['status'].lower()}")
    if th != t["terms_hash"]:
        dbm.audit(conn, user_id, "trade.stale_hash", "trade", trade_id)
        raise DomainError("TERMS_CHANGED", "the terms shown are out of date", current=json.loads(t["terms_json"]))
    share, phone = _consent(conn, user_id, share_contact, shown_phone_hash)
    conn.execute("INSERT INTO trade_approvals(id, trade_id, user_id, terms_hash, share_contact, shared_phone, decided_at) VALUES(?,?,?,?,?,?,?)",
                 (dbm.new_id(), trade_id, user_id, t["terms_hash"], share, phone, clock.iso()))
    dbm.audit(conn, user_id, "trade.approve", "trade", trade_id, {"shared_contact": bool(share)})
    n = conn.execute("SELECT COUNT(*) FROM trade_approvals WHERE trade_id=? AND terms_hash=?", (trade_id, t["terms_hash"])).fetchone()[0]
    if n >= 2:
        commit_trade(conn, trade_id)
    return trade_view(conn, user_id, trade_id)


def commit_trade(conn: sqlite3.Connection, trade_id: str) -> None:
    """SYSTEM function: only the approval service calls it, inside the second approval's transaction (D2, R-TRD-04)."""
    t = conn.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    if t["status"] == "COMMITTED":
        return
    if t["status"] != "PENDING" or t["expires_at"] < clock.iso():
        raise DomainError("INVALID_STATE", "trade cannot be committed")
    ap = conn.execute("SELECT user_id FROM trade_approvals WHERE trade_id=? AND terms_hash=?", (trade_id, t["terms_hash"])).fetchall()
    if {a["user_id"] for a in ap} != {t["seller_id"], t["buyer_id"]}:
        raise DomainError("PRECONDITION_FAILED", "both parties must approve identical terms")
    terms = json.loads(t["terms_json"])
    q = terms["quantity_g"]
    cur = conn.execute("UPDATE listings SET quantity_available_g = quantity_available_g - ? WHERE id=? AND status='PUBLISHED' AND available_until >= ? AND quantity_available_g >= ?",
                       (q, t["listing_id"], clock.today_ist().isoformat(), q))
    if cur.rowcount != 1:
        conn.execute("UPDATE trades SET status='CANCELLED', cancel_reason='INVENTORY_UNAVAILABLE' WHERE id=? AND status='PENDING'", (trade_id,))
        conn.execute("UPDATE offers SET status='EXPIRED' WHERE id=?", (t["offer_id"],))
        dbm.audit(conn, None, "trade.cancel", "trade", trade_id, {"reason": "INVENTORY_UNAVAILABLE"})
        return
    conn.execute("INSERT INTO inventory_ledger(id, listing_id, trade_id, delta_g, created_at) VALUES(?,?,?,?,?)", (dbm.new_id(), t["listing_id"], trade_id, -q, clock.iso()))
    conn.execute("UPDATE listings SET status='SOLD_OUT' WHERE id=? AND quantity_available_g=0", (t["listing_id"],))
    cur = conn.execute("UPDATE trades SET status='COMMITTED', committed_at=? WHERE id=? AND status='PENDING'", (clock.iso(), trade_id))
    if cur.rowcount != 1:
        raise DomainError("INVALID_STATE", "trade changed during commit")
    snaps = {}
    for role, uid in (("seller", t["seller_id"]), ("buyer", t["buyer_id"])):
        u = conn.execute("SELECT handle, display_name, district, state FROM users WHERE id=?", (uid,)).fetchone()
        a = conn.execute("SELECT share_contact, shared_phone FROM trade_approvals WHERE trade_id=? AND user_id=?", (trade_id, uid)).fetchone()
        snaps[role] = {"user_id": uid, "handle": u["handle"], "display_name": u["display_name"], "district": u["district"], "state": u["state"],
                       "phone": a["shared_phone"] if a["share_contact"] else None}
    n = conn.execute("SELECT next_no FROM receipt_counter WHERE id=1").fetchone()[0]
    conn.execute("UPDATE receipt_counter SET next_no=? WHERE id=1", (n + 1,))
    conn.execute("INSERT INTO receipts(id, trade_id, receipt_no, terms_json, terms_hash, seller_snapshot, buyer_snapshot, created_at) VALUES(?,?,?,?,?,?,?,?)",
                 (dbm.new_id(), trade_id, n, t["terms_json"], t["terms_hash"], json.dumps(snaps["seller"]), json.dumps(snaps["buyer"]), clock.iso()))
    dbm.audit(conn, None, "trade.commit", "trade", trade_id, {"receipt_no": n, "contact_shared": [r for r in ("seller", "buyer") if snaps[r]["phone"]]})


def cancel_trade(conn: sqlite3.Connection, user_id: str, trade_id: str, reason: str = "CANCELLED_BY_PARTY") -> dict[str, Any]:
    t = conn.execute("SELECT * FROM trades WHERE id=? AND (seller_id=? OR buyer_id=?)", (trade_id, user_id, user_id)).fetchone()
    if not t:
        raise DomainError("NOT_FOUND", "trade not found")
    t = expire_if_needed(conn, t)
    if t["status"] != "PENDING":
        raise DomainError("INVALID_STATE", f"trade is {t['status'].lower()}")
    conn.execute("UPDATE trades SET status='CANCELLED', cancel_reason=? WHERE id=?", (reason, trade_id))
    _reopen_offer(conn, t["offer_id"])
    dbm.audit(conn, user_id, "trade.cancel", "trade", trade_id, {"reason": reason})
    return trade_view(conn, user_id, trade_id)


def trade_view(conn: sqlite3.Connection, user_id: str, trade_id: str) -> dict[str, Any]:
    t = conn.execute("SELECT * FROM trades WHERE id=? AND (seller_id=? OR buyer_id=?)", (trade_id, user_id, user_id)).fetchone()
    if not t:
        raise DomainError("NOT_FOUND", "trade not found")
    t = expire_if_needed(conn, t)
    terms = json.loads(t["terms_json"])
    appr = {a["user_id"] for a in conn.execute("SELECT user_id FROM trade_approvals WHERE trade_id=? AND terms_hash=?", (trade_id, t["terms_hash"]))}
    other = t["buyer_id"] if t["seller_id"] == user_id else t["seller_id"]
    o = conn.execute("SELECT handle, display_name, district FROM users WHERE id=?", (other,)).fetchone()
    me = conn.execute("SELECT contact_phone FROM users WHERE id=?", (user_id,)).fetchone()
    rec = conn.execute("SELECT id, receipt_no FROM receipts WHERE trade_id=?", (trade_id,)).fetchone()
    return {"id": t["id"], "status": t["status"], "cancel_reason": t["cancel_reason"], "terms": terms, "terms_hash": t["terms_hash"], "expires_at": t["expires_at"],
            "committed_at": t["committed_at"], "my_role": "seller" if t["seller_id"] == user_id else "buyer",
            "approved_by_me": user_id in appr, "approved_by_other": other in appr,
            "counterparty": {"handle": o["handle"], "display_name": o["display_name"], "district": o["district"]},
            "my_phone": me["contact_phone"], "my_phone_hash": phone_hash(me["contact_phone"]),
            "receipt_id": rec["id"] if rec else None, "receipt_no": rec["receipt_no"] if rec else None}


def receipt_view(conn: sqlite3.Connection, user_id: str, receipt_id: str) -> dict[str, Any]:
    r = conn.execute("SELECT r.*, t.seller_id, t.buyer_id, t.committed_at FROM receipts r JOIN trades t ON t.id=r.trade_id WHERE r.id=? AND (t.seller_id=? OR t.buyer_id=?)",
                     (receipt_id, user_id, user_id)).fetchone()
    if not r:
        raise DomainError("NOT_FOUND", "receipt not found")
    seller, buyer = json.loads(r["seller_snapshot"]), json.loads(r["buyer_snapshot"])
    mine, other = (seller, buyer) if r["seller_id"] == user_id else (buyer, seller)
    mine = {k: v for k, v in mine.items() if k not in ("phone", "user_id")}  # a user never needs their own number echoed
    other_phone = other.get("phone")
    other = {k: v for k, v in other.items() if k not in ("phone", "user_id")}
    return {"id": r["id"], "receipt_no": r["receipt_no"], "trade_id": r["trade_id"], "committed_at": r["committed_at"], "terms": json.loads(r["terms_json"]),
            "terms_hash": r["terms_hash"], "me": mine, "counterparty": other, "counterparty_phone": other_phone,
            "my_role": "seller" if r["seller_id"] == user_id else "buyer", "disclaimer": CLAUSE, "unverified_note": "Phone numbers are shared as entered and are not verified."}


def history(conn: sqlite3.Connection, user_id: str, *, commodity: str | None = None, status: str | None = None, counterparty: str | None = None,
            date_from: str | None = None, date_to: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    q = "SELECT t.id FROM trades t WHERE (t.seller_id=? OR t.buyer_id=?)"
    args: list[Any] = [user_id, user_id]
    q += " AND t.status=?" if status else " AND t.status='COMMITTED'"
    args.append(status) if status else None
    if date_from:
        q += " AND t.committed_at >= ?"; args.append(date_from)
    if date_to:
        q += " AND t.committed_at <= ?"; args.append(date_to)
    out = []
    for r in conn.execute(q + " ORDER BY COALESCE(t.committed_at, t.created_at) DESC LIMIT ?", (*args, limit)).fetchall():
        v = trade_view(conn, user_id, r["id"])
        if commodity and v["terms"]["commodity"] != commodity:
            continue
        if counterparty and counterparty.casefold() not in (v["counterparty"]["display_name"] + v["counterparty"]["handle"]).casefold():
            continue
        out.append(v)
    return out


def inbox(conn: sqlite3.Connection, user_id: str) -> dict[str, Any]:
    from .offers import offer_view
    offers_to_me, offers_from_me, awaiting, notices = [], [], [], []
    for o in conn.execute("SELECT * FROM offers WHERE (to_user_id=? OR from_user_id=?) AND status <> 'DRAFT' ORDER BY created_at DESC LIMIT 60", (user_id, user_id)):
        o = sweep(conn, o)
        v = offer_view(conn, o, user_id)
        if o["status"] == "OPEN" and o["to_user_id"] == user_id:
            offers_to_me.append(v)
        elif o["from_user_id"] == user_id and o["status"] in ("OPEN", "COUNTERED", "ACCEPTED"):
            done = conn.execute("SELECT 1 FROM trades WHERE offer_id=? AND status='COMMITTED'", (o["id"],)).fetchone()
            if not done:  # a committed deal is shown as a receipt, not as an open offer (MV-09)
                offers_from_me.append(v)
        elif o["status"] in ("DECLINED", "WITHDRAWN", "EXPIRED") and o["created_at"] > clock.plus(days=-7):
            notices.append({"kind": "offer_" + o["status"].lower(), "offer": v})
    for t in conn.execute("SELECT id FROM trades WHERE (seller_id=? OR buyer_id=?) ORDER BY created_at DESC LIMIT 40", (user_id, user_id)):
        v = trade_view(conn, user_id, t["id"])
        if v["status"] == "PENDING":
            if not v["approved_by_me"]:
                awaiting.append(v)
            else:
                notices.append({"kind": "trade_waiting", "trade": v})
        elif v["status"] in ("CANCELLED", "EXPIRED"):
            notices.append({"kind": "trade_" + v["status"].lower(), "trade": v})
        elif v["status"] == "COMMITTED":
            notices.append({"kind": "trade_committed", "trade": v})
    return {"offers_to_me": offers_to_me, "offers_from_me": offers_from_me, "trades_awaiting_me": awaiting, "notices": notices[:30]}


def _prepare_ref(c: sqlite3.Connection, a: dict[str, Any]) -> str | None:
    o = c.execute("SELECT * FROM offers WHERE id=?", (a["offer_id"],)).fetchone()
    return terms_hash(build_terms(c, o)) if o else None


pending.REF_HASH["prepare_trade"] = _prepare_ref
