"""Bounded agent turn: plan (LLM) -> validate -> execute tool -> evaluate -> compose (design §4).

Max 5 executed tool calls and a wall-clock budget per turn (R-AGT-01.2). The model proposes; code decides.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from typing import Any

from .. import clock, i18n
from .. import db as dbm
from ..config import settings
from ..tools import deal_tools, market_tools  # noqa: F401  (registers tools)
from ..tools.registry import REGISTRY, Caller
from ..voice import quality
from . import actions, composer, intent, planner
from .actions import BUILDERS, NeedsInput, missing_slot
from .composer import Reply
from .state import Facts, build_facts, load_conversation, planner_context, save_state

NEEDS_INPUT = {"COMMODITY_AMBIGUOUS", "COMMODITY_UNKNOWN", "PLACE_AMBIGUOUS", "UNIT_UNSUPPORTED", "QUANTITY_OUT_OF_RANGE",
               "PRICE_OUT_OF_RANGE", "NUMBER_NOT_GROUNDED", "PRICE_UNIT_MISSING", "VALIDATION_FAILED", "PRECONDITION_FAILED"}


def stateguard(conn: sqlite3.Connection, caller: Caller, f: Facts, done: list[str]) -> list[str]:
    """Legal actions for the caller and workflow state (design §4.4). SYSTEM tools are never offered (R-AGT-04.2)."""
    allowed = ["get_market_prices"]
    if not f.slots.get("commodity") and not f.commodity_options:
        allowed.append("search_markets")
    if caller.authenticated:
        allowed += [n for n in actions.ALWAYS_FOR_USERS if n in REGISTRY and n in BUILDERS]
        allowed += [n for n, cond in actions.STATE_CONDITIONS.items() if n in REGISTRY and n in BUILDERS and cond(conn, caller, f)]
    return [a for a in allowed if REGISTRY[a].kind != "SYSTEM"] + ["ask", "respond"]


def _guard(action: str, f: Facts, caller: Caller, done: list[str], allowed: list[str], before: dict[str, Any] | None = None) -> str:
    """Deterministic workflow rules applied to the model's choice (design §4.4, R-AGT-08.2). They never add authority."""
    s = f.slots
    # a spoken correction updates the draft before anything is published
    if action == "publish_listing" and (f.new_quantity or f.new_price) and "create_listing" not in done and "create_listing" in allowed:
        return "create_listing"
    # a sell draft without a price is preceded by a market lookup so the user hears a reference price
    if action == "create_listing" and not s.get("price_paise_per_kg") and not s.get("last_median") and s.get("commodity") \
            and "get_market_prices" not in done and "get_market_prices" in allowed:
        return "get_market_prices"
    # the model answered "respond" although the words ask for a price of a crop that code resolved: look it up (read-only)
    if action == "respond" and not done and s.get("commodity") and "get_market_prices" in allowed and intent.classify(f.text) == "price":
        return "get_market_prices"
    # the current words must really ask for a write step; a pending draft or a garbled turn never revives one (MV-02, MV-03)
    before = before or {}
    if not intent.explicit_ok(action, f.text, goal_state=before.get("goal"), awaiting=before.get("awaiting"),
                              new_values=f.new_quantity or f.new_price, done=done):
        goal = intent.classify(f.text)
        if goal == "buy" and "search_sellers" in allowed and "search_sellers" not in done:
            return "search_sellers"
        if goal in ("price", "sell") and "get_market_prices" in allowed and "get_market_prices" not in done and s.get("commodity"):
            return "get_market_prices"
        return "respond"
    return action


def _trace_rows(conn: sqlite3.Connection, turn_id: str) -> list[dict[str, Any]]:
    return [{"tool": r["tool"], "args": json.loads(r["args_json"] or "{}"), "authz": r["authz_decision"], "status": r["status"],
             "error_code": r["error_code"], "ms": r["duration_ms"]}
            for r in conn.execute("SELECT * FROM tool_executions WHERE turn_id=? ORDER BY created_at, rowid", (turn_id,))]


def run_turn(conn: sqlite3.Connection, caller: Caller, *, text: str, lang: str, conversation_id: str | None = None,
             source: str = "text", low_confidence: bool = False,
             progress: Callable[[dict[str, str]], None] | None = None) -> dict[str, Any]:
    t_start, turn_id = time.time(), dbm.new_id()
    cid, state = load_conversation(conn, caller, conversation_id, lang)
    f = build_facts(conn, caller, text, lang, state)
    s = f.slots
    done: list[str] = []
    runs: list[tuple[str, dict[str, Any]]] = []
    plan_trace: list[dict[str, Any]] = []
    ask: NeedsInput | None = None
    goal = s.get("goal")
    context = planner_context(state)
    seller_search = intent.classify(f.text) == "buy" and bool(intent.SEARCH.search(f.text.casefold()) and not intent.REQUIREMENT.search(f.text.casefold()))
    repeat_search = f.crop_correction and state.get("goal") == "buy"
    bulk_discount = bool(intent.BULK_DISCOUNT.search(f.text))
    err_reply: Reply | None = None
    llm_down = busy = False
    # an unusable transcript is never planned on: the user is asked to retry or edit (MV-01, defence in depth)
    unclear = source == "voice" and quality.assess(f.text) is not None

    for step in range(0 if unclear else settings.max_tool_calls + 2):
        remaining = settings.turn_seconds - (time.time() - t_start)
        if remaining <= 0:
            break
        allowed = stateguard(conn, caller, f, done)
        crop, qty, price = bool(s.get("commodity")), bool(s.get("quantity_g")), bool(s.get("price_paise_per_kg"))
        # A standalone market lookup already has all the information the planner would use.
        direct_price = (
            not done and not state.get("awaiting") and state.get("goal") in (None, "price")
            and f.new_commodity and not f.mentions and not low_confidence
            and intent.classify(f.text) == "price" and "get_market_prices" in allowed
        )
        try:
            if f.crop_correction:
                action = "search_sellers" if repeat_search and "search_sellers" in allowed else "respond"
                choice = planner.Choice("buy" if repeat_search else (goal or "other"), action, "correction")
            elif direct_price and not llm_down:
                choice = planner.Choice("price", "get_market_prices", "direct")
            else:
                if llm_down or not planner.llm_ready():
                    raise planner.LlmUnavailable("not_ready")
                if progress:
                    progress({"type": "planning"})
                choice = planner.llm_choose(f.text, crop, qty, price, done, [a for a in allowed if a not in done or a in ("ask", "respond")],
                                            visitor=not caller.authenticated, timeout=min(settings.planner_timeout_s, remaining), context=context)
        except planner.LlmBusy:
            busy = True
            break
        except planner.LlmUnavailable:
            llm_down = True  # once the model has stalled this turn, the remaining steps use the rules
            choice = planner.rules_choose(f.text, crop, done, allowed)
        action = "search_sellers" if seller_search and not done and "search_sellers" in allowed else _guard(choice.action, f, caller, done, allowed, state)
        if action != choice.action:
            corrected_goal = "buy" if action == "search_sellers" else choice.goal
            plan_trace.append({"step": step + 1, "planner": "guard", "goal": corrected_goal, "action": action, "ms": choice.ms, "was": choice.action})
            choice = planner.Choice(corrected_goal, action, "guard", choice.ms)
        else:
            plan_trace.append({"step": step + 1, "planner": choice.source, "goal": choice.goal, "action": choice.action, "ms": choice.ms,
                               "cache_n": choice.cache_n, "prompt_n": choice.prompt_n})
        if choice.goal != "other" or not goal:
            goal = choice.goal
        if choice.action == "respond":
            break
        if choice.action == "ask":
            ask = missing_slot(goal, f, caller)
            break
        if choice.action in done or choice.action not in allowed:
            break
        try:
            args = BUILDERS[choice.action](conn, caller, f)
        except NeedsInput as n:
            ask = n
            break
        path = "direct" if direct_price and not llm_down else "fallback" if llm_down else choice.source
        if progress:
            progress({"type": "tool_start", "tool": action, "path": path})
        res = actions.execute(conn, caller, action, args, conversation_id=cid, turn_id=turn_id)
        if progress:
            progress({"type": "tool_end", "tool": action, "status": "ok" if res["ok"] else "error"})
        done.append(choice.action)
        runs.append((choice.action, res))
        if res["ok"]:
            actions.after(choice.action, res["result"], f)
            if choice.action in ("create_listing", "create_purchase_requirement") and res["result"].get("missing_fields"):
                ask = missing_slot("sell", f, caller) or NeedsInput("price")
                break
            if choice.action in actions.TERMINAL or goal == "price" or not caller.authenticated:
                break  # a finished action answers the question; no further planning call needed
            continue
        code = res["error"]["code"]
        if code in NEEDS_INPUT:
            ask = NeedsInput("commodity") if "COMMODITY" in code else NeedsInput("location" if "PLACE" in code else "quantity")
        else:
            err_reply = composer.error_reply(code, lang, commodity=s.get("commodity"), extra=res["error"])
        break

    if unclear:
        s, goal = dict(state), state.get("goal")  # nothing from an unusable transcript is remembered
    s["goal"] = goal
    replies: list[Reply] = []
    if unclear:
        replies.append(composer._r("unclear_speech", lang, {}))
    if not unclear and f.crop_correction:
        replies.append(composer._r("crop_corrected", lang, {"commodity": i18n.local_commodity(s["commodity"], lang)}))
    if not unclear and bulk_discount:
        replies.append(composer._r("bulk_discount", lang, {}))
    if busy:
        replies.append(composer._r("busy", lang, {}))
    for name, res in runs:
        if res["ok"]:
            replies.extend(actions.compose_result(name, res["result"], f, caller, lang))
    if err_reply:
        replies.append(err_reply)
    if not busy and err_reply is None and ask is None and not runs and not replies:
        ask = missing_slot(goal, f, caller) if goal in ("price", "sell", "buy") else None
    if ask is not None:
        s["awaiting"] = ask.slot
        replies.append(composer.ask_reply(ask, lang, s))
    else:
        s["awaiting"] = None
    if goal in ("sell", "buy", "negotiate") and not caller.authenticated and not busy and not unclear:
        replies.append(composer._r("need_signin", lang, {}))
    if not replies:
        replies.append(composer._r("respond_help_user" if caller.authenticated else "respond_help", lang, {}))
    if llm_down and runs:
        replies.append(composer._r("llm_down_rules", lang, {}))

    out_replies: list[dict[str, Any]] = []
    with dbm.tx(conn):
        conn.execute("INSERT INTO messages(id, conversation_id, role, text, lang, turn_id, created_at) VALUES(?,?,?,?,?,?,?)",
                     (dbm.new_id(), cid, "user", f.text, lang, turn_id, clock.iso()))
        for r in replies:
            mid = dbm.new_id()
            conn.execute("INSERT INTO messages(id, conversation_id, role, text, speech_text, lang, template_id, params_json, cards_json, turn_id, created_at)"
                         " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (mid, cid, "assistant", r.text, r.speech_text, lang, r.template_id, json.dumps(r.params, ensure_ascii=False, default=str),
                          json.dumps(r.cards, ensure_ascii=False, default=str), turn_id, clock.iso()))
            out_replies.append({"id": mid, "text": r.text, "template_id": r.template_id, "cards": r.cards, "has_speech": bool(r.speech_text)})
        save_state(conn, cid, s, lang)
        conn.execute("INSERT OR REPLACE INTO turn_metrics(turn_id, asr_ms, llm_ms, tools_ms, created_at) VALUES(?,?,?,?,?)",
                     (turn_id, None, sum(p.get("ms") or 0 for p in plan_trace), sum(r[1].get("ms") or 0 for r in runs), clock.iso()))
    return {"conversation_id": cid, "turn_id": turn_id, "replies": out_replies, "goal": goal,
            "planner": plan_trace, "trace": _trace_rows(conn, turn_id), "confirm_numbers": [str(m.value) for m in f.mentions] if low_confidence else [],
            "llm_available": not llm_down}


__all__ = ["Facts", "run_turn", "stateguard"]
