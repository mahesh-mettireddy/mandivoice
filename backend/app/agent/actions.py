"""Per-action argument builders (code, not model), state conditions, slot bookkeeping and result composition.

Arguments are grounded by construction: they come only from this utterance's role-tagged mentions, earlier grounded slots,
or stored rows (R-AGT-05.2). The model chooses *which* action; it never writes numbers, ids or names.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from .. import clock
from .. import db as dbm
from ..domain.units import DomainError
from ..services import offers as offers_svc
from ..services import proposals
from ..tools.registry import REGISTRY, Caller, run_tool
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


def _qty(f: Facts, required: bool) -> dict[str, Any] | None:
    g = f.slots.get("quantity_g")
    if not g:
        if required:
            raise NeedsInput("quantity")
        return None
    return {"value": str(Decimal(g) / 1000), "unit": "kg"}


def _price(f: Facts, required: bool) -> dict[str, Any] | None:
    s = f.slots
    if s.get("price_paise_per_kg"):
        return {"value": str(Decimal(s["price_paise_per_kg"]) / 100), "per": "kg"}
    if s.get("price_value"):
        raise NeedsInput("price_unit", value=s["price_value"])
    if required:
        raise NeedsInput("price")
    return None


# ---------------- builders ----------------
def b_get_market_prices(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    _common(f)
    s = f.slots
    return {"commodity": s["commodity"], "state": s.get("state"), "district": s.get("district")}


def b_search_markets(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    return {"query": f.text[:80], "kind": "commodity"}


def b_create_listing(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    _common(f)
    s = f.slots
    args: dict[str, Any] = {"commodity": s["commodity"], "quantity": _qty(f, True), "state": s.get("state"), "district": s.get("district")}
    pr = _price(f, False)
    if pr:
        args["ask_price"] = pr
    lid = s.get("listing_id")
    if lid:
        row = conn.execute("SELECT status FROM listings WHERE id=? AND seller_id=?", (lid, c.user_id)).fetchone()
        if row and row["status"] == "DRAFT":
            args["listing_id"] = lid
    return args


def b_publish_listing(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    if not f.slots.get("listing_id"):
        raise NeedsInput("listing_first")
    return {"listing_id": f.slots["listing_id"]}


def b_search_sellers(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    _common(f)
    s = f.slots
    a: dict[str, Any] = {"commodity": s["commodity"], "state": s.get("state"), "district": s.get("district")}
    q = _qty(f, False)
    if q:
        a["min_quantity"] = q
    return a


def b_draft_offer(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    cands = f.slots.get("candidates") or []
    if not cands:
        raise NeedsInput("no_candidates")
    a: dict[str, Any] = {"listing_id": cands[0]}
    q, p = _qty(f, False), _price(f, False)
    if q:
        a["quantity"] = q
    if p:
        a["price"] = p
    return a


def b_submit_offer(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    oid = f.slots.get("offer_draft_id")
    if not oid:
        d = offers_svc.my_draft_offer(conn, c.user_id or "")
        oid = d["id"] if d else None
    if not oid:
        raise NeedsInput("no_candidates")
    return {"offer_id": oid}


def b_submit_counteroffer(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    o = offers_svc.latest_open_to(conn, c.user_id or "")
    if not o:
        raise NeedsInput("no_open_offer")
    a: dict[str, Any] = {"parent_offer_id": o["id"]}
    q, p = _qty(f, False), _price(f, False)
    if not p:
        raise NeedsInput("price")
    a["price"] = p
    if q:
        a["quantity"] = q
    return a


def b_prepare_trade(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    o = offers_svc.latest_open_to(conn, c.user_id or "")
    if not o:
        raise NeedsInput("no_open_offer")
    return {"offer_id": o["id"]}


def b_cancel_pending_trade(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    t = conn.execute("SELECT id FROM trades WHERE (seller_id=? OR buyer_id=?) AND status='PENDING' ORDER BY created_at DESC LIMIT 1", (c.user_id, c.user_id)).fetchone()
    if not t:
        raise NeedsInput("no_open_offer")
    return {"trade_id": t["id"]}


def b_get_trade_history(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    a: dict[str, Any] = {"limit": 5}
    if f.slots.get("commodity") and f.commodity_options == []:
        pass
    return a


def b_create_requirement(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    _common(f)
    s = f.slots
    a: dict[str, Any] = {"commodity": s["commodity"], "quantity": _qty(f, True), "state": s.get("state"), "district": s.get("district")}
    p = _price(f, False)
    if p:
        a["max_price"] = p
    if s.get("requirement_id"):
        a["requirement_id"] = s["requirement_id"]
    return a


def b_publish_requirement(conn: sqlite3.Connection, c: Caller, f: Facts) -> dict[str, Any]:
    if not f.slots.get("requirement_id"):
        raise NeedsInput("no_candidates")
    return {"requirement_id": f.slots["requirement_id"]}


BUILDERS: dict[str, Callable[[sqlite3.Connection, Caller, Facts], dict[str, Any]]] = {
    "get_market_prices": b_get_market_prices, "search_markets": b_search_markets, "create_listing": b_create_listing,
    "publish_listing": b_publish_listing, "search_sellers": b_search_sellers, "draft_offer": b_draft_offer, "submit_offer": b_submit_offer,
    "submit_counteroffer": b_submit_counteroffer, "prepare_trade": b_prepare_trade, "cancel_pending_trade": b_cancel_pending_trade,
    "get_trade_history": b_get_trade_history, "create_purchase_requirement": b_create_requirement, "publish_requirement": b_publish_requirement,
}


# ---------------- state conditions (design §4.4) ----------------
def _draft_complete(conn: sqlite3.Connection, c: Caller, f: Facts) -> bool:
    lid = f.slots.get("listing_id")
    r = conn.execute("SELECT 1 FROM listings WHERE id=? AND seller_id=? AND status='DRAFT' AND ask_price_paise_per_kg IS NOT NULL", (lid, c.user_id)).fetchone() if lid else None
    return bool(r)


def _has_offer_draft(conn: sqlite3.Connection, c: Caller, f: Facts) -> bool:
    return bool(f.slots.get("offer_draft_id") and conn.execute("SELECT 1 FROM offers WHERE id=? AND from_user_id=? AND status='DRAFT'", (f.slots["offer_draft_id"], c.user_id)).fetchone())


def _open_offer_to_me(conn: sqlite3.Connection, c: Caller, f: Facts) -> bool:
    return offers_svc.latest_open_to(conn, c.user_id or "") is not None


def _pending_trade(conn: sqlite3.Connection, c: Caller, f: Facts) -> bool:
    return bool(conn.execute("SELECT 1 FROM trades WHERE (seller_id=? OR buyer_id=?) AND status='PENDING'", (c.user_id, c.user_id)).fetchone())


STATE_CONDITIONS: dict[str, Callable[[sqlite3.Connection, Caller, Facts], bool]] = {
    "publish_listing": _draft_complete,
    "submit_offer": _has_offer_draft,
    "draft_offer": lambda conn, c, f: bool(f.slots.get("candidates")),
    "submit_counteroffer": _open_offer_to_me,
    "prepare_trade": _open_offer_to_me,
    "cancel_pending_trade": _pending_trade,
    "publish_requirement": lambda conn, c, f: bool(f.slots.get("requirement_id")),
}
ALWAYS_FOR_USERS = ("create_listing", "search_sellers", "get_trade_history", "create_purchase_requirement")
# After these succeed the question is answered; no further planning call is needed
TERMINAL = {"search_sellers", "get_trade_history", "publish_listing", "publish_requirement", "submit_offer", "submit_counteroffer", "prepare_trade", "cancel_pending_trade"}


# ---------------- execution ----------------
def execute(conn: sqlite3.Connection, c: Caller, action: str, args: dict[str, Any], *, conversation_id: str, turn_id: str) -> dict[str, Any]:
    tool = REGISTRY[action]
    if tool.kind != "GATED":
        return run_tool(conn, c, action, args, conversation_id=conversation_id, turn_id=turn_id)
    # gated: create a pending action and the approval card; nothing is executed (R-AGT-06.1)
    t0 = time.time()
    status, code = "pending_approval", None
    try:
        if action == "submit_counteroffer":
            q = None
            if args.get("quantity"):
                from ..domain.units import quantity_to_grams
                q = quantity_to_grams(args["quantity"]["value"], args["quantity"]["unit"])
            from ..domain.units import price_to_paise_per_kg
            p = price_to_paise_per_kg(args["price"]["value"], args["price"]["per"])
            out = proposals.propose_counter(conn, c.user_id or "", args["parent_offer_id"], q, p, turn_id)
        else:
            out = proposals.propose(conn, c.user_id or "", action, args, turn_id)
        res = {"ok": True, "tool": action, "result": {"proposal": out}}
    except DomainError as e:
        status, code = "error", e.code
        res = {"ok": False, "tool": action, "error": {"code": e.code, "message": str(e), **e.extra}}
    ms = int((time.time() - t0) * 1000)
    conn.execute("INSERT INTO tool_executions(id, conversation_id, turn_id, tool, args_json, authz_decision, status, error_code, duration_ms, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (dbm.new_id(), conversation_id, turn_id, action, json.dumps(args, default=str), "approval_required", status, code, ms, clock.iso()))
    res["ms"] = ms
    return res


# ---------------- slot updates ----------------
def after(action: str, result: dict[str, Any], f: Facts) -> None:
    s = f.slots
    if action == "get_market_prices":
        s["last_median"] = result.get("stats", {}).get("suggested_ask_paise_per_kg")
    elif action == "create_listing":
        s["listing_id"] = result["id"]
        if result.get("reference_paise_per_kg"):
            s["last_median"] = result["reference_paise_per_kg"]
    elif action == "create_purchase_requirement":
        s["requirement_id"] = result["id"]
    elif action == "search_sellers":
        s["candidates"] = [c["listing_id"] for c in result["candidates"]][:5]
    elif action == "draft_offer":
        s["offer_draft_id"] = result["id"]


def compose_result(action: str, result: dict[str, Any], f: Facts, caller: Caller, lang: str) -> list[Any]:
    from . import composer
    s = f.slots
    if action == "get_market_prices":
        return composer.market_reply(result, lang, result["commodity"])
    if action == "create_listing":
        return composer.listing_reply(result, lang)
    if action == "create_purchase_requirement":
        return composer.requirement_reply(result, lang)
    if action == "search_sellers":
        return composer.match_reply(result, lang, s.get("commodity") or "", s.get("quantity_g"))
    if action == "get_trade_history":
        return composer.history_reply(result, lang)
    if action in ("publish_listing", "publish_requirement", "submit_offer", "submit_counteroffer", "prepare_trade", "cancel_pending_trade"):
        return composer.proposal_reply(result["proposal"], lang)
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
