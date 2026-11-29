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
    place = i18n.local_place(geo.get("state") if not geo.get("widened") else None, geo.get("district"), lang) or ""
    clause = i18n.place_clause(place, lang)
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
                                       "disclaimer": res["disclaimer"], "median_paise_per_kg": med, "n_markets": n}}
    out = [_r(tid, lang, params(False), params(True), [card])]
    if geo.get("widened"):
        geo_txt = "all India"
        out.insert(0, _r("widened", lang, {"geo": geo_txt}))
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


def ask_reply(n: NeedsInput, lang: str, ctx: dict[str, Any]) -> Reply:
    s = n.slot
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


__all__ = ["Reply", "market_reply", "error_reply", "ask_reply", "DomainError"]
