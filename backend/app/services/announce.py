"""System-originated assistant messages (confirmations and inbox events), rendered per user language from stored records.

Numbers, parties and statuses come only from the committed rows (R-TRD-09.1). Contact numbers are never placed in a message.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .. import clock, i18n
from .. import db as dbm


def _lang(conn: sqlite3.Connection, user_id: str) -> str:
    r = conn.execute("SELECT preferred_lang FROM users WHERE id=?", (user_id,)).fetchone()
    return r["preferred_lang"] if r and r["preferred_lang"] in i18n.LANGS else "en"


def _conversation(conn: sqlite3.Connection, user_id: str, lang: str) -> str:
    r = conn.execute("SELECT id FROM conversations WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (user_id,)).fetchone()
    if r:
        return r["id"]
    cid = dbm.new_id()
    conn.execute("INSERT INTO conversations(id, user_id, language, state_json, created_at) VALUES(?,?,?,?,?)", (cid, user_id, lang, "{}", clock.iso()))
    return cid


def say(conn: sqlite3.Connection, user_id: str, tid: str, build: Any, cards: list[dict[str, Any]] | None = None, *, lang: str | None = None) -> dict[str, Any]:
    """build(lang, speech) -> params dict. Returns {id, text}."""
    lang = lang or _lang(conn, user_id)
    text = i18n.render(tid, lang, build(lang, False))
    speech = i18n.render(tid, lang, build(lang, True), speech=True)
    mid, cid = dbm.new_id(), _conversation(conn, user_id, lang)
    conn.execute("INSERT INTO messages(id, conversation_id, role, text, speech_text, lang, template_id, cards_json, turn_id, created_at) VALUES(?,?,?,?,?,?,?,?,NULL,?)",
                 (mid, cid, "assistant", text, speech, lang, tid, json.dumps(cards or [], ensure_ascii=False), clock.iso()))
    return {"id": mid, "text": text, "template_id": tid}


def _terms_params(terms: dict[str, Any], lang: str, speech: bool) -> dict[str, Any]:
    return {"qty": i18n.qty(terms["quantity_g"], lang, speech), "commodity": i18n.local_commodity(terms["commodity"], lang),
            "price": i18n.money(terms["price_paise_per_kg"], lang, speech), "total": i18n.money(terms["total_paise"], lang, speech)}


def reason_text(reason: str | None, lang: str) -> str:
    key = f"reason_{reason}"
    cat = i18n._catalog(lang)
    return cat.get(key, reason or "")


def after_tool(conn: sqlite3.Connection, user_id: str, tool: str, result: dict[str, Any]) -> dict[str, Any] | None:
    """Confirmation for the acting user plus events for the counterparty. Returns the actor's message."""
    mine: dict[str, Any] | None = None
    if tool == "publish_listing":
        r = result
        mine = say(conn, user_id, "published", lambda lg, sp: {"qty": i18n.qty(r["quantity_total_g"], lg, sp), "commodity": i18n.local_commodity(r["commodity"], lg),
                                                              "price": i18n.money(r["ask_price_paise_per_kg"], lg, sp)})
    elif tool in ("submit_offer", "submit_counteroffer"):
        mine = say(conn, user_id, "counter_sent" if tool == "submit_counteroffer" else "offer_sent", lambda lg, sp: {})
        say(conn, result["to_user_id"], "offer_received", lambda lg, sp: {"qty": i18n.qty(result["quantity_g"], lg, sp), "price": i18n.money(result["price_paise_per_kg"], lg, sp)})
    elif tool == "prepare_trade":
        t = result
        mine = say(conn, user_id, "trade_prepared", lambda lg, sp: _terms_params(t["terms"], lg, sp))
        other = t["terms"]["buyer_id"] if t["my_role"] == "seller" else t["terms"]["seller_id"]
        me = conn.execute("SELECT display_name FROM users WHERE id=?", (user_id,)).fetchone()["display_name"]
        say(conn, other, "trade_awaiting_you", lambda lg, sp: {**_terms_params(t["terms"], lg, sp), "other": "" if sp else me})
    elif tool == "cancel_pending_trade":
        t = result
        mine = say(conn, user_id, "trade_cancelled", lambda lg, sp: {"reason": reason_text(t["cancel_reason"], lg)})
        other = t["terms"]["buyer_id"] if t["my_role"] == "seller" else t["terms"]["seller_id"]
        say(conn, other, "trade_cancelled", lambda lg, sp: {"reason": reason_text(t["cancel_reason"], lg)})
    return mine


def trade_committed(conn: sqlite3.Connection, trade_id: str) -> None:
    """Spoken/written confirmation for both parties, rendered from the committed record (R-TRD-09.1)."""
    t = conn.execute("SELECT * FROM trades WHERE id=? AND status='COMMITTED'", (trade_id,)).fetchone()
    if not t:
        return
    terms = json.loads(t["terms_json"])
    rec = conn.execute("SELECT id, receipt_no FROM receipts WHERE trade_id=?", (trade_id,)).fetchone()
    for uid in (t["seller_id"], t["buyer_id"]):
        say(conn, uid, "trade_committed", lambda lg, sp: {**_terms_params(terms, lg, sp), "receipt": rec["receipt_no"]},
            cards=[{"type": "receipt_link", "data": {"receipt_id": rec["id"], "receipt_no": rec["receipt_no"]}}])


def trade_cancelled_for_other(conn: sqlite3.Connection, trade_id: str, actor: str) -> None:
    t = conn.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    if not t:
        return
    for uid in (t["seller_id"], t["buyer_id"]):
        say(conn, uid, "trade_cancelled", lambda lg, sp: {"reason": reason_text(t["cancel_reason"], lg)})
