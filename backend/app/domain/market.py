"""Market record normalization, freshness and the deterministic price recommendation (R-DATA-02/03/07)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from .units import DomainError, paise_per_quintal_to_per_kg

MAX_TEXT = 80


def _paise(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int((Decimal(str(v)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except Exception:  # noqa: BLE001
        return None


def _txt(v: Any) -> str:
    return "".join(ch for ch in str(v or "") if ch.isprintable())[:MAX_TEXT].strip()


def normalize_record(raw: dict[str, Any], *, origin: str, source_version: str | None, retrieved_at: str) -> dict[str, Any] | None:
    """Validate one provider row (R-DATA-01.4). Returns None for invalid rows. Prices are rupees per quintal."""
    try:
        d = date.fromisoformat(str(raw.get("date") or raw.get("arrival_date"))[:10])
    except ValueError:
        return None
    commodity, state, market = _txt(raw.get("commodity")), _txt(raw.get("state")), _txt(raw.get("market"))
    modal = _paise(raw.get("modal_price"))
    if not (commodity and state and market) or modal is None or modal <= 0:
        return None
    return {
        "origin": origin, "commodity": commodity, "variety": _txt(raw.get("variety")), "grade": _txt(raw.get("grade")),
        "state": state, "district": _txt(raw.get("district")), "market": market, "obs_date": d.isoformat(),
        "min_paise_per_quintal": _paise(raw.get("min_price")), "max_paise_per_quintal": _paise(raw.get("max_price")),
        "modal_paise_per_quintal": modal, "source_version": source_version, "retrieved_at": retrieved_at,
    }


def freshness(obs: date, today: date) -> str:
    """today | recent (within 3 calendar days inclusive) | historical (R-DATA-03.1)."""
    if obs == today:
        return "today"
    return "recent" if timedelta(0) < today - obs <= timedelta(days=3) else "historical"


def public_record(r: dict[str, Any], today: date) -> dict[str, Any]:
    return {
        "commodity": r["commodity"], "variety": r["variety"], "grade": r["grade"], "state": r["state"],
        "district": r["district"], "market": r["market"], "obs_date": r["obs_date"],
        "min_paise_per_quintal": r["min_paise_per_quintal"], "max_paise_per_quintal": r["max_paise_per_quintal"],
        "modal_paise_per_quintal": r["modal_paise_per_quintal"],
        "modal_paise_per_kg": paise_per_quintal_to_per_kg(r["modal_paise_per_quintal"]),
        "freshness": freshness(date.fromisoformat(r["obs_date"]), today), "origin": r["origin"],
    }


def _median_paise(vals: list[int]) -> int:
    s = sorted(vals)
    n = len(s)
    if n % 2:
        return s[n // 2]
    return int((Decimal(s[n // 2 - 1] + s[n // 2]) / 2).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _per_market(rows: list[dict[str, Any]], variety: str | None) -> dict[str, int]:
    by_market: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_market.setdefault(r["market"], []).append(r)
    out: dict[str, int] = {}
    for m, rs in by_market.items():
        pick = [x for x in rs if variety and x["variety"].casefold() == variety.casefold()] or rs
        out[m] = paise_per_quintal_to_per_kg(int(median([x["modal_paise_per_quintal"] for x in pick])))
    return out


def recommend(rows: list[dict[str, Any]], *, today: date, state: str | None, district: str | None,
              metro_districts: list[str] | None, variety: str | None = None, min_markets: int = 3) -> dict[str, Any]:
    """Median modal price per kg over distinct markets in the narrowest qualifying geography (R-DATA-07.1)."""
    recent = [r for r in rows if 0 <= (today - date.fromisoformat(r["obs_date"])).days <= 3]
    ladder: list[tuple[str, list[dict[str, Any]]]] = []
    if district and state:
        ladder.append((f"district {district}", [r for r in recent if r["state"] == state and r["district"].casefold() == district.casefold()]))
    if metro_districts and state:
        ms = {d.casefold() for d in metro_districts}
        ladder.append(("metro area", [r for r in recent if r["state"] == state and r["district"].casefold() in ms]))
    if state:
        ladder.append((f"state {state}", [r for r in recent if r["state"] == state]))
    ladder.append(("national", recent))
    for label, rs in ladder:
        pm = _per_market(rs, variety)
        if len(pm) >= min_markets:
            vals = list(pm.values())
            identical = all(
                r["min_paise_per_quintal"] == r["max_paise_per_quintal"] == r["modal_paise_per_quintal"] for r in rs
            )
            return {
                "suggested_ask_paise_per_kg": _median_paise(vals), "geography_used": label, "n_markets": len(pm),
                "min_paise_per_kg": min(vals), "median_paise_per_kg": _median_paise(vals), "max_paise_per_kg": max(vals),
                "identical_prices": identical, "per_market": [{"market": m, "modal_paise_per_kg": v} for m, v in sorted(pm.items())],
                "latest_obs_date": max(r["obs_date"] for r in rs),
            }
    return {"suggested_ask_paise_per_kg": None, "geography_used": None, "n_markets": 0, "identical_prices": False,
            "per_market": [], "latest_obs_date": max((r["obs_date"] for r in rows), default=None)}


def check_price_band(price_paise_per_kg: int, reference_median: int | None) -> dict[str, Any] | None:
    """R-MKT-01.4: warn when below 0.5x or above 2x the reference median."""
    if not reference_median:
        return {"code": "no_reference"}
    if price_paise_per_kg < reference_median / 2 or price_paise_per_kg > reference_median * 2:
        return {"code": "out_of_band", "reference_paise_per_kg": reference_median}
    return None


__all__ = ["normalize_record", "freshness", "public_record", "recommend", "check_price_band", "DomainError"]
