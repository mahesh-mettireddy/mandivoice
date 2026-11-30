"""Reply composition: template choice is a pure function of (tool results, workflow state). The LLM cannot choose
templates or alter placeholders (design §9.4). Display text and speech text are rendered from the same stored values."""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median
from typing import Any

from .. import i18n
from ..domain.units import DomainError
from .actions import NeedsInput


@dataclass
class Reply:
    template_id: str
    text: str
    speech_text: str
    params: dict[str, Any] = field(default_factory=dict)
    cards: list[dict[str, Any]] = field(default_factory=list)


def _r(tid: str, lang: str, disp: dict[str, Any], speech: dict[str, Any] | None = None, cards: list[dict[str, Any]] | None = None) -> Reply:
    return Reply(tid, i18n.render(tid, lang, disp), i18n.render(tid, lang, speech if speech is not None else disp, speech=True), disp, cards or [])


def market_reply(res: dict[str, Any], lang: str, commodity: str) -> list[Reply]:
    recs, stats, geo = res["records"], res["stats"], res["geography"]
    com_disp = i18n.local_commodity(commodity, lang)
    scope = geo.get("scope", "all_india")
    place = i18n.scope_text(scope, geo.get("state"), geo.get("district"), lang) or ""
    clause = i18n.scope_clause(scope, geo.get("state"), geo.get("district"), lang)
    fresh = i18n.freshness_text(res["freshness"], res["latest_obs_date"], lang)
    vals = [r["modal_paise_per_kg"] for r in recs]
    n = stats["n_markets"] or len({r["market"] for r in recs})
    med = stats["median_paise_per_kg"] if stats.get("suggested_ask_paise_per_kg") else (int(median(vals)) if vals else 0)

    def params(speech: bool) -> dict[str, Any]:
        return {"commodity": com_disp, "place": clause, "median": i18n.money(med, lang, speech), "n": n,
                "min": i18n.money(stats.get("min_paise_per_kg") or min(vals, default=0), lang, speech),
                "max": i18n.money(stats.get("max_paise_per_kg") or max(vals, default=0), lang, speech), "fresh": fresh}

    if stats.get("suggested_ask_paise_per_kg") is None:
        tid = "price_few"
    elif stats.get("identical_prices"):
        tid = "price_single"
    else:
        tid = "price_summary"
    card = {"type": "market", "data": {"commodity": commodity, "commodity_local": com_disp, "place": place, "records": recs[:12],
                                       "stats": stats, "freshness": res["freshness"], "latest_obs_date": res["latest_obs_date"],
                                       "provenance": res["provenance"], "geography": geo, "providers_tried": res["providers_tried"],
                                       "disclaimer": res["disclaimer"], "median_paise_per_kg": med, "n_markets": n,
                                       "scope": scope, "n_total": geo.get("n_total", len(recs))}}
    out = [_r(tid, lang, params(False), params(True), [card])]
    requested = geo.get("requested_scope", "all_india")
    if requested != "all_india" and scope != requested:  # say so when the card covers a wider area than was asked (MV-04)
        out.insert(0, _r("widened", lang, {"geo": i18n.scope_text(scope, geo.get("state"), geo.get("district"), lang)}))
    return out


def error_reply(code: str, lang: str, *, commodity: str | None = None, extra: dict[str, Any] | None = None) -> Reply:
    extra = extra or {}
    if code == "DATA_UNAVAILABLE":
        tried = ", ".join(f"{t['provider']} ({t['result']})" for t in extra.get("providers_tried", []))
        return _r("no_market_data", lang, {"commodity": i18n.local_commodity(commodity, lang) if commodity else "", "sources": tried},
                  {"commodity": i18n.local_commodity(commodity, lang) if commodity else "", "sources": ""})
    if code == "AUTH_REQUIRED":
        return _r("need_signin", lang, {})
    if code in ("COMMODITY_UNKNOWN", "COMMODITY_AMBIGUOUS"):
        return _r("ask_commodity", lang, {})
    if code == "INVENTORY_UNAVAILABLE":
        return _r("inventory_unavailable", lang, {})
    if code == "TERMS_CHANGED":
        return _r("terms_changed", lang, {})
    if code == "RATE_LIMITED":
        return _r("rate_limited", lang, {})
    return _r("error_generic", lang, {})


def listing_reply(res: dict[str, Any], lang: str) -> list[Reply]:
    com = i18n.local_commodity(res["commodity"], lang)

    def p(speech: bool) -> dict[str, Any]:
        d = {"qty": i18n.qty(res["quantity_total_g"], lang, speech), "commodity": com}
        if res.get("ask_price_paise_per_kg"):
            d["price"] = i18n.money(res["ask_price_paise_per_kg"], lang, speech)
            d["total"] = i18n.money(res["total_value_paise"] or 0, lang, speech)
        return d
    card = {"type": "listing", "data": res}
    if res.get("ask_price_paise_per_kg"):
        out = [_r("draft_ready", lang, p(False), p(True), [card])]
        w = res.get("price_warning")
        if w and w["code"] == "out_of_band":
            med = res["reference_paise_per_kg"]
            out.append(_r("price_warning", lang, {"median": i18n.money(med, lang)}, {"median": i18n.money(med, lang, True)}))
        elif w and w["code"] == "no_reference":
            out.append(_r("no_reference", lang, {}))
        return out
    return [_r("draft_saved", lang, p(False), p(True), [card])]


def requirement_reply(res: dict[str, Any], lang: str) -> list[Reply]:
    def p(speech: bool) -> dict[str, Any]:
        return {"qty": i18n.qty(res["quantity_required_g"], lang, speech), "commodity": i18n.local_commodity(res["commodity"], lang)}
    return [_r("requirement_draft", lang, p(False), p(True), [{"type": "requirement", "data": res}])]


def proposal_reply(prop: dict[str, Any], lang: str) -> list[Reply]:
    card = prop["card"]
    d = card["data"]["summary"]
    kind = d.get("kind")

    def p(speech: bool) -> dict[str, Any]:
        if kind == "offer":
            return {"qty": i18n.qty(d["quantity_g"], lang, speech), "price": i18n.money(d["price_paise_per_kg"], lang, speech), "total": i18n.money(d["total_paise"], lang, speech)}
        if kind == "trade":
            t = d["terms"]
            return {"qty": i18n.qty(t["quantity_g"], lang, speech), "commodity": i18n.local_commodity(t["commodity"], lang),
                    "price": i18n.money(t["price_paise_per_kg"], lang, speech), "total": i18n.money(t["total_paise"], lang, speech)}
        return {}
    tid = {"offer": "offer_draft", "trade": "trade_review"}.get(kind, "approval_needed")
    return [_r(tid, lang, p(False), p(True), [card])]


def match_reply(res: dict[str, Any], lang: str, commodity: str, wanted_g: int | None = None) -> list[Reply]:
    cands = res["candidates"]
    com = i18n.local_commodity(commodity, lang)
    if not cands:
        tid = "only_own" if res.get("only_own_match") else "no_sellers"
        return [_r(tid, lang, {"commodity": com}, None, [{"type": "empty_market", "data": {"commodity": commodity}}])]
    best = cands[0]

    def p(speech: bool) -> dict[str, Any]:
        place = i18n.local_place(best["state"], best["district"], lang)
        return {"n": len(cands), "commodity": com, "qty": i18n.qty(best["available_g"], lang, speech), "price": i18n.money(best["ask_price_paise_per_kg"], lang, speech), "place": place}
    return [_r("match_summary", lang, p(False), p(True), [{"type": "match", "data": {**c, "wanted_g": wanted_g}} for c in cands[:5]])]


def history_reply(res: dict[str, Any], lang: str) -> list[Reply]:
    ts = res["trades"]
    if not ts:
        return [_r("history_empty", lang, {})]
    last = ts[0]["terms"]

    def p(speech: bool) -> dict[str, Any]:
        return {"n": len(ts), "qty": i18n.qty(last["quantity_g"], lang, speech), "commodity": i18n.local_commodity(last["commodity"], lang), "price": i18n.money(last["price_paise_per_kg"], lang, speech)}
    return [_r("history_summary", lang, p(False), p(True), [{"type": "history", "data": {"trades": ts}}])]


def ask_reply(n: NeedsInput, lang: str, ctx: dict[str, Any]) -> Reply:
    s = n.slot
    if s == "no_candidates":
        return _r("no_candidates", lang, {})
    if s == "no_open_offer":
        return _r("no_open_offer", lang, {})
    if s == "listing_first":
        return _r("need_listing_first", lang, {})
    com = i18n.local_commodity(ctx.get("commodity") or "", lang) if ctx.get("commodity") else ""
    if s == "commodity":
        return _r("ask_commodity", lang, {})
    if s == "commodity_choice":
        opts = " / ".join(i18n.local_commodity(o, lang) for o in n.params.get("options", []))
        return _r("ask_commodity_choice", lang, {"options": opts})
    if s == "quantity":
        return _r("ask_quantity", lang, {"commodity": com})
    if s == "price_unit":
        return _r("ask_price_unit", lang, {"value": n.params.get("value", "")})
    if s == "price":
        med = ctx.get("last_median")
        if med:
            return _r("ask_price", lang, {"median": i18n.money(med, lang)}, {"median": i18n.money(med, lang, True)})
        return _r("ask_price_no_ref", lang, {})
    if s == "location":
        return _r("ask_location", lang, {})
    return _r("respond_help", lang, {})


__all__ = ["DomainError", "Reply", "ask_reply", "error_reply", "market_reply"]
