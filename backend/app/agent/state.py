"""Conversation working memory and per-turn facts. Business facts live in tables, never here (R-AGT-03.2)."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .. import clock
from .. import db as dbm
from ..domain import numbers as nm
from ..domain.resolve import _commodities, _geo, resolve_commodity, resolve_place
from ..domain.units import DomainError, clean_text, price_to_paise_per_kg, quantity_to_grams
from ..tools.registry import Caller
from . import intent

EMPTY: dict[str, Any] = {"goal": None, "commodity": None, "quantity_g": None, "price_paise_per_kg": None, "price_value": None,
                         "state": None, "district": None, "awaiting": None, "listing_id": None, "offer_draft_id": None,
                         "candidates": [], "last_median": None, "options": []}


@dataclass
class Facts:
    text: str
    lang: str
    mentions: list[nm.Mention]
    slots: dict[str, Any]
    commodity_options: list[str] = field(default_factory=list)
    new_commodity: bool = False
    crop_correction: bool = False
    new_quantity: bool = False
    new_price: bool = False
    errors: list[str] = field(default_factory=list)


def load_conversation(conn: sqlite3.Connection, caller: Caller, conversation_id: str | None, lang: str) -> tuple[str, dict[str, Any]]:
    if conversation_id:
        row = conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        owned = row and ((caller.user_id and row["user_id"] == caller.user_id) or (not caller.user_id and row["visitor_id"] == caller.visitor_id and row["user_id"] is None))
        if not owned:
            raise DomainError("NOT_FOUND", "conversation not found")
        return row["id"], {**EMPTY, **json.loads(row["state_json"] or "{}")}
    cid = dbm.new_id()
    exp = clock.plus(hours=24) if not caller.user_id else None
    with dbm.tx(conn):
        conn.execute("INSERT INTO conversations(id, user_id, visitor_id, language, state_json, created_at, expires_at) VALUES(?,?,?,?,?,?,?)",
                     (cid, caller.user_id, None if caller.user_id else caller.visitor_id, lang, json.dumps(EMPTY), clock.iso(), exp))
    return cid, dict(EMPTY)


def save_state(conn: sqlite3.Connection, cid: str, state: dict[str, Any], lang: str) -> None:
    conn.execute("UPDATE conversations SET state_json=?, language=? WHERE id=?", (json.dumps(state), lang, cid))


def build_facts(conn: sqlite3.Connection, caller: Caller, text: str, lang: str, state: dict[str, Any]) -> Facts:
    text = clean_text(text, 500)
    ms = nm.extract(text)
    f = Facts(text=text, lang=lang, mentions=ms, slots=dict(state))
    s = f.slots
    # commodity: resolved by code from the user's own words; keep earlier value unless the user names a new one
    correction = intent.CROP_CORRECTION.search(text)
    cands = resolve_commodity(correction[1] if correction else text, conn)
    # An approximate spelling match cannot replace an established topic.
    if state.get("commodity") or correction:
        cands = [candidate for candidate in cands if candidate["score"] >= 0.8]
    if cands:
        top = [c for c in cands if c["score"] >= cands[0]["score"]]
        if len(top) > 1:
            f.commodity_options = [c["name"] for c in top][:3]
            s["options"] = f.commodity_options
            if s.get("commodity") not in f.commodity_options:
                s["commodity"] = None
        else:
            s["commodity"], s["options"] = top[0]["name"], []
            f.new_commodity = top[0]["score"] >= 0.8
            f.crop_correction = correction is not None
    # place
    p = resolve_place(text, conn)
    if p["district"] or p["state"]:
        s["state"], s["district"] = p["state"], p["district"]
    elif not s.get("state") and caller.state:
        s["state"], s["district"] = caller.state, caller.district
    # quantity and price (grounded in this utterance's mentions)
    q = nm.find(ms, "quantity")
    if len(q) > 1 and (purchase := intent.BUY_QUANTITY.search(text)):
        q = nm.find(nm.extract(purchase[1]), "quantity") or q
    if q:
        try:
            s["quantity_g"] = quantity_to_grams(q[0].value, q[0].unit or "kg")
            f.new_quantity = True
        except DomainError as e:
            f.errors.append(e.code)
    pr = nm.find(ms, "price")
    if pr:
        s["price_value"] = str(pr[0].value)
        if pr[0].unit:
            try:
                s["price_paise_per_kg"] = price_to_paise_per_kg(pr[0].value, pr[0].unit)
                f.new_price = True
            except DomainError as e:
                f.errors.append(e.code)
        else:
            s["price_paise_per_kg"] = None
    elif s.get("awaiting") == "price_unit" and s.get("price_value"):
        units = [u for u in {nm.UNITS.get(w, nm.UNITS.get(w.casefold())) for w in nm.tokenize(text)} if u]
        if units:
            try:
                s["price_paise_per_kg"] = price_to_paise_per_kg(Decimal(s["price_value"]), units[0])
                f.new_price = True
            except DomainError as e:
                f.errors.append(e.code)
    return f


def planner_context(state: dict[str, Any]) -> dict[str, Any]:
    """Allowlisted prior-turn facts. Never send stored messages, contact data, or provider text."""
    context = {}
    goal = state.get("goal")
    if goal in ("price", "sell", "buy", "negotiate", "history", "other"):
        context["goal"] = goal
    crop = state.get("commodity")
    if any(entry["name"] == crop for entry in _commodities()):
        context["crop"] = crop
    district = state.get("district")
    if any(entry["name"] == district for entry in _geo()["districts"]):
        context["district"] = district
    quantity = state.get("quantity_g")
    if type(quantity) is int and quantity > 0:
        context["quantity_g"] = quantity
    awaiting = state.get("awaiting")
    if awaiting in intent.FOLLOW_UP_SLOTS:
        context["awaiting"] = awaiting
    return context
