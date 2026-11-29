"""REST parity for the marketplace tools, approvals, trades, inbox, history and receipts (R-TOOL-04.1).

Gated actions create pending actions exactly as the agent does; taps (approve trade, decline, withdraw, cancel) are direct.
"""
from __future__ import annotations

import hmac
import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import clock, db as dbm, i18n
from ..domain.units import DomainError
from ..services import announce, listings, offers, pending, proposals, trades
from ..services.ratelimit import limiter
from ..tools import deal_tools  # noqa: F401  (registers tools)
from ..tools.registry import Caller, run_tool
from .deps import caller_from, get_conn, session_row

router = APIRouter(prefix="/api")


def user_ctx(request: Request, conn) -> Caller:
    row = session_row(conn, request)
    if not row:
        raise HTTPException(401, {"error": {"code": "AUTH_REQUIRED", "message": "sign in required"}})
    if request.method not in ("GET", "HEAD", "OPTIONS") and not hmac.compare_digest(request.headers.get("x-csrf-token", ""), row["csrf_token"]):
        raise HTTPException(403, {"error": {"code": "FORBIDDEN", "message": "missing CSRF token"}})
    return caller_from(conn, request)


def _tool(conn, c: Caller, name: str, args: dict[str, Any]) -> dict[str, Any]:
    r = run_tool(conn, c, name, args)
    if not r["ok"]:
        e = r["error"]
        raise DomainError(e["code"], e["message"], **{k: v for k, v in e.items() if k not in ("code", "message")})
    return r["result"]


# ---------------- listings / requirements ----------------
@router.get("/listings/mine")
def my_listings(request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    rows = conn.execute("SELECT * FROM listings WHERE seller_id=? AND status <> 'CLOSED' ORDER BY created_at DESC LIMIT 50", (c.user_id,)).fetchall()
    reqs = conn.execute("SELECT * FROM requirements WHERE buyer_id=? AND status <> 'CLOSED' ORDER BY created_at DESC LIMIT 50", (c.user_id,)).fetchall()
    return {"listings": [listings.listing_dict(r) for r in rows], "requirements": [{**{k: r[k] for k in r.keys()}, "draft_hash": listings.req_hash(r)} for r in reqs]}


@router.post("/listings")
def create_listing(body: deal_tools.CreateListingIn, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return _tool(conn, c, "create_listing", json.loads(body.model_dump_json()))


@router.post("/listings/{lid}/publish-proposal")
def publish_proposal(lid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return proposals.propose(conn, c.user_id or "", "publish_listing", {"listing_id": lid})


@router.post("/listings/{lid}/close")
def close_listing(lid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    with dbm.tx(conn):
        return listings.close_listing(conn, c.user_id or "", lid)


@router.post("/requirements")
def create_requirement(body: deal_tools.CreateRequirementIn, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return _tool(conn, c, "create_purchase_requirement", json.loads(body.model_dump_json()))


@router.post("/requirements/{rid}/publish-proposal")
def publish_req_proposal(rid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return proposals.propose(conn, c.user_id or "", "publish_requirement", {"requirement_id": rid})


@router.get("/sellers")
def sellers(request: Request, commodity: str, state: str | None = None, district: str | None = None, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return _tool(conn, c, "search_sellers", {"commodity": commodity, "state": state, "district": district})


# ---------------- offers ----------------
class DraftIn(BaseModel):
    listing_id: str
    quantity: deal_tools.Qty | None = None
    price: deal_tools.Price | None = None


@router.post("/offers/draft")
def offer_draft(body: DraftIn, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return _tool(conn, c, "draft_offer", json.loads(body.model_dump_json()))


@router.post("/offers/{oid}/propose")
def offer_propose(oid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return proposals.propose(conn, c.user_id or "", "submit_offer", {"offer_id": oid})


class CounterIn(BaseModel):
    quantity: deal_tools.Qty | None = None
    price: deal_tools.Price | None = None


@router.post("/offers/{oid}/counter")
def offer_counter(oid: str, body: CounterIn, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return proposals.propose_counter(conn, c.user_id or "", oid, deal_tools._g(body.quantity), deal_tools._p(body.price))


@router.post("/offers/{oid}/accept")
def offer_accept(oid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return proposals.propose(conn, c.user_id or "", "prepare_trade", {"offer_id": oid})


@router.post("/offers/{oid}/decline")
def offer_decline(oid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    with dbm.tx(conn):
        return offers.decline(conn, c.user_id or "", oid)


@router.post("/offers/{oid}/withdraw")
def offer_withdraw(oid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    with dbm.tx(conn):
        return offers.withdraw(conn, c.user_id or "", oid)


@router.get("/offers/{oid}/chain")
def offer_chain(oid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return {"chain": offers.chain_for(conn, c.user_id or "", oid)}


# ---------------- approvals ----------------
class DecisionIn(BaseModel):
    decision: str
    args_hash: str = Field(max_length=100)
    acknowledge_price_warning: bool = False
    share_contact: bool = False
    shown_phone_hash: str | None = Field(default=None, max_length=100)


@router.get("/approvals/{pid}/card")
def approval_card(pid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return proposals.approval_card(conn, c.user_id or "", pid)


@router.post("/approvals/{pid}/decision")
def decision(pid: str, body: DecisionIn, request: Request, idempotency_key: str | None = Header(default=None), conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    if not limiter.hit(f"u:decide:{c.user_id}", 30):
        raise DomainError("RATE_LIMITED", "too many requests")
    out = pending.decide(conn, c, pid, decision=body.decision, args_hash=body.args_hash, idem_key=idempotency_key,
                         extra={"acknowledge_price_warning": body.acknowledge_price_warning, "share_contact": body.share_contact, "shown_phone_hash": body.shown_phone_hash})
    if out.get("status") == "FAILED":
        e = out["error"]
        raise DomainError(e["code"], e["message"], **{k: v for k, v in e.items() if k not in ("code", "message")})
    if out.get("status") == "EXECUTED":
        with dbm.tx(conn):
            msg = announce.after_tool(conn, c.user_id or "", out["tool"], out["result"])
        out["confirmation"] = msg
    return out


# ---------------- trades ----------------
class TradeApproveIn(BaseModel):
    terms_hash: str = Field(max_length=100)
    share_contact: bool = False
    shown_phone_hash: str | None = Field(default=None, max_length=100)


@router.get("/trades/{tid}")
def trade_get(tid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return trades.trade_view(conn, c.user_id or "", tid)


@router.post("/trades/{tid}/approve")
def trade_approve(tid: str, body: TradeApproveIn, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    if not limiter.hit(f"u:decide:{c.user_id}", 30):
        raise DomainError("RATE_LIMITED", "too many requests")
    before = conn.execute("SELECT status FROM trades WHERE id=?", (tid,)).fetchone()
    with dbm.tx(conn):
        v = trades.approve_trade(conn, c.user_id or "", tid, body.terms_hash, body.share_contact, body.shown_phone_hash)
        if v["status"] == "COMMITTED" and before and before["status"] != "COMMITTED":
            announce.trade_committed(conn, tid)
        elif v["status"] == "CANCELLED":
            announce.trade_cancelled_for_other(conn, tid, c.user_id or "")
    if v["status"] == "CANCELLED":
        raise DomainError("INVENTORY_UNAVAILABLE", "that quantity is no longer available")
    return v


@router.post("/trades/{tid}/reject")
def trade_reject(tid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    with dbm.tx(conn):
        v = trades.cancel_trade(conn, c.user_id or "", tid, "REJECTED")
        announce.trade_cancelled_for_other(conn, tid, c.user_id or "")
    return v


@router.post("/trades/{tid}/cancel")
def trade_cancel(tid: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    with dbm.tx(conn):
        v = trades.cancel_trade(conn, c.user_id or "", tid)
        announce.trade_cancelled_for_other(conn, tid, c.user_id or "")
    return v


# ---------------- inbox, history, receipts ----------------
@router.get("/inbox")
def inbox(request: Request, since: str | None = None, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    out = trades.inbox(conn, c.user_id or "")
    pend = []
    for p in conn.execute("SELECT id FROM pending_actions WHERE user_id=? AND status='PENDING' AND expires_at > ? ORDER BY created_at DESC LIMIT 10", (c.user_id, clock.iso())):
        pend.append(proposals.approval_card(conn, c.user_id or "", p["id"]))
    out["pending_cards"] = pend
    msgs = []
    if since:
        for m in conn.execute("SELECT m.id, m.text, m.template_id, m.cards_json, m.lang, m.created_at FROM messages m JOIN conversations cv ON cv.id=m.conversation_id "
                              "WHERE cv.user_id=? AND m.role='assistant' AND m.turn_id IS NULL AND m.created_at > ? ORDER BY m.created_at LIMIT 20", (c.user_id, since)):
            msgs.append({"id": m["id"], "text": m["text"], "template_id": m["template_id"], "cards": json.loads(m["cards_json"] or "[]"), "has_speech": True, "created_at": m["created_at"]})
    out["new_messages"] = msgs
    out["server_time"] = clock.iso()
    return out


@router.get("/history")
def history(request: Request, commodity: str | None = None, conn=Depends(get_conn)) -> dict[str, Any]:
    c = user_ctx(request, conn)
    return {"trades": trades.history(conn, c.user_id or "", commodity=commodity)}


@router.get("/receipts/{rid}")
def receipt(rid: str, request: Request, conn=Depends(get_conn)) -> Any:
    from fastapi.responses import JSONResponse
    c = user_ctx(request, conn)
    return JSONResponse(trades.receipt_view(conn, c.user_id or "", rid), headers={"Cache-Control": "no-store"})


@router.post("/approvals/{pid}/speech")
def approval_speech(pid: str, request: Request, conn=Depends(get_conn)) -> Response:
    """Spoken reading of an approval card in the user's language, rendered from the stored terms (R-UI-03.3)."""
    from ..agent.composer import proposal_reply
    from ..voice.engine import tts
    from ..voice.tts import TtsBusy, TtsUnavailable
    c = user_ctx(request, conn)
    card = proposals.approval_card(conn, c.user_id or "", pid)
    lang = c.language if c.language in i18n.LANGS else "en"
    reply = proposal_reply({"card": card}, lang)[0]
    try:
        wav = tts.synthesize(reply.speech_text, lang)
    except (TtsUnavailable, TtsBusy):
        raise HTTPException(503, {"error": {"code": "TTS_NOT_READY", "message": "voice not ready"}})
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.get("/places")
def places(lang: str = "en") -> list[dict[str, Any]]:
    from ..domain.resolve import _geo
    g = _geo()
    key = lang if lang in ("hi", "te") else "en"
    out = []
    for s in g["states"]:
        ds = [{"name": d["name"], "local": (d.get(key) or d["en"])[0].title() if key == "en" else d[key][0]} for d in g["districts"] if d["state"] == s["name"]]
        out.append({"name": s["name"], "local": (s.get(key) or s["en"])[0].title() if key == "en" else s[key][0], "districts": ds})
    return out


_ = i18n