"""Deterministic match scoring (R-MKT-03.2). The LLM never scores or ranks."""
from __future__ import annotations

from typing import Any

from .resolve import match_geography_rank

GEO_POINTS = {"district": 30, "metro": 25, "state": 15, "other": 0}


def score_listing(listing: dict[str, Any], need: dict[str, Any]) -> dict[str, Any] | None:
    """Return {score 0..100, reasons[{code, points}]} or None when the commodity does not match."""
    if listing["commodity"] != need["commodity"]:
        return None
    reasons: list[dict[str, Any]] = []
    variety = 10 if (not need.get("variety") or (listing.get("variety") or "").casefold() == need["variety"].casefold()) else 0
    reasons.append({"code": "variety", "points": variety})
    geo = match_geography_rank(listing.get("state"), listing.get("district"), need.get("state"), need.get("district"))
    reasons.append({"code": f"geo_{geo}", "points": GEO_POINTS[geo]})
    want = need.get("quantity_g") or 0
    cover = 1.0 if want <= 0 else min(1.0, listing["quantity_available_g"] / want)
    reasons.append({"code": "quantity_cover", "points": int(round(30 * cover))})
    ask, mx = listing.get("ask_price_paise_per_kg"), need.get("max_price_paise_per_kg")
    if mx is None or (ask is not None and ask <= mx):
        price_pts = 30
    elif ask is None:
        price_pts = 0
    else:
        price_pts = int(round(30 * max(0.0, 1 - (ask - mx) / mx)))
    reasons.append({"code": "price", "points": price_pts})
    return {"score": sum(r["points"] for r in reasons), "reasons": reasons}


def rank(listings: list[dict[str, Any]], need: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for l in listings:
        s = score_listing(l, need)
        if s:
            out.append({**l, **s})
    out.sort(key=lambda x: (-x["score"], x.get("published_at") or "", x["id"]))
    return out
