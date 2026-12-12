"""M04. Dated wholesale observations, never executable supply."""

from collections.abc import Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any, Protocol
from unicodedata import normalize
from uuid import UUID
from zoneinfo import ZoneInfo

from shared.core import Fault, Uow, require

INDIA = ZoneInfo("Asia/Kolkata")
Record = dict[str, Any]


class MarketDataPort(Protocol):
    async def fetch(self, commodity: str, state: str) -> list[Record]: ...


def normalized(value: str) -> str:
    return normalize("NFC", " ".join(value.split()).casefold())


def paise_per_kg(rupees_per_quintal: Decimal) -> int:
    # 100 paise per rupee / 100 kg per quintal.
    if not rupees_per_quintal.is_finite() or not 0 < rupees_per_quintal <= 10**12:
        raise ValueError("invalid price")
    amount = int(rupees_per_quintal.to_integral_value(rounding=ROUND_HALF_UP))
    if amount == 0:
        raise ValueError("sub-paise observation")
    return amount


def catalogue(u: Uow, query: str = "", cursor: int = 0, limit: int = 100) -> Record:
    items = u.all(
        """
        SELECT c.id,c.canonical_name,c.kind,
          COALESCE((SELECT jsonb_agg(jsonb_build_object('id',v.id,'name',v.name) ORDER BY v.name)
                    FROM varieties v WHERE v.commodity_id=c.id),'[]'::jsonb) AS varieties
        FROM commodities c WHERE c.enabled AND (
          :q='' OR strpos(lower(c.canonical_name),:q)>0 OR
          EXISTS (SELECT 1 FROM commodity_aliases a WHERE a.commodity_id=c.id
                  AND strpos(a.normalized_alias,:q)>0))
        ORDER BY c.canonical_name,c.id LIMIT :n OFFSET :skip
    """,
        q=normalized(query),
        n=limit + 1,
        skip=cursor,
    )
    return {"items": items[:limit], "next_cursor": cursor + limit if len(items) > limit else None}


def summarize(
    prices: Sequence[Record],
    today: date,
    recent_days: int,
    history_days: int,
    live_keys: frozenset[str] = frozenset(),
) -> Record:
    """Priority is freshness, then geographic scope. Never average different lots."""
    for days, kind in [(recent_days, "RECENT_CACHED"), (history_days, "HISTORICAL")]:
        eligible = [r for r in prices if today - timedelta(days=days) <= r["observed_on"] <= today]
        for scope in ("LOCAL", "DISTRICT", "STATE"):
            rows = [r for r in eligible if r["scope"] == scope]
            if not rows:
                continue
            rows.sort(key=lambda r: (-r["observed_on"].toordinal(), r["market"], str(r.get("variety"))))
            date_of_report = rows[0]["observed_on"]
            rows = [r for r in rows if r["observed_on"] == date_of_report]
            comparable = len({(r.get("variety"), r.get("grade")) for r in rows}) == 1
            # Collapse duplicate market/date keys. Never aggregate a mixed-variety/grade series.
            samples = {
                (r["market"], r["district"], r["observed_on"]): Decimal(r["modal_paise_per_kg"])
                for r in rows
                if r["modal_paise_per_kg"] is not None
            }
            summary = None
            if comparable and len(samples) >= 3:
                summary = int(median(samples.values()).to_integral_value(rounding=ROUND_HALF_UP))
            if kind == "RECENT_CACHED" and all(r.get("source_record_key") in live_keys for r in rows):
                kind = "LIVE"
            return {
                "kind": kind,
                "geographic_scope": scope,
                "observed_on": date_of_report,
                "age_days": (today - date_of_report).days,
                "sample_count": len(rows),
                "source": ", ".join(sorted({r["source"] for r in rows})),
                "median_paise_per_kg": summary,
                "prices": rows[:100],
                "truncated": len(rows) > 100,
                "reason": None if comparable else "MIXED_VARIETY_OR_GRADE",
            }
    return {
        "kind": "UNAVAILABLE",
        "geographic_scope": "NONE",
        "source": None,
        "observed_on": None,
        "age_days": None,
        "sample_count": 0,
        "prices": [],
        "median_paise_per_kg": None,
        "reason": "NO_COMPARABLE_OBSERVATIONS",
        "truncated": False,
    }


def reference(
    u: Uow,
    commodity_id: UUID,
    locality_id: UUID,
    variety_id: UUID | None = None,
    grade: str | None = None,
    *,
    recent_days: int = 3,
    history_days: int = 30,
    live_keys: frozenset[str] = frozenset(),
) -> Record:
    require(0 <= recent_days <= history_days, "INVALID_FRESHNESS_POLICY")
    area = u.one(
        """SELECT c.canonical_name AS commodity,l.state,l.district,l.office_name
      FROM commodities c CROSS JOIN localities l
      WHERE c.enabled AND c.id=:commodity AND l.id=:locality
        AND (CAST(:variety AS uuid) IS NULL OR EXISTS
        (SELECT 1 FROM varieties WHERE commodity_id=c.id AND id=:variety))""",
        commodity=commodity_id,
        locality=locality_id,
        variety=variety_id,
    )
    if not area:
        raise Fault("UNKNOWN_REFERENCE", 404)
    today = u.now().astimezone(INDIA).date()
    rows = u.all(
        """
      SELECT m.market,m.state,m.district,v.name AS variety,m.grade,m.source,m.source_uri,
        m.source_record_key,m.observed_on,m.retrieved_at,m.original_unit,
        CAST(m.raw_min AS text) AS raw_min,CAST(m.raw_modal AS text) AS raw_modal,
        CAST(m.raw_max AS text) AS raw_max,m.min_paise_per_kg,m.modal_paise_per_kg,m.max_paise_per_kg,
        CASE WHEN lower(m.district)<>lower(:district) THEN 'STATE'
             WHEN lower(m.market) IN (lower(:office),lower(:office)||' apmc') THEN 'LOCAL'
             ELSE 'DISTRICT' END AS scope
      FROM market_observations m LEFT JOIN varieties v ON v.id=m.variety_id
      WHERE m.commodity_id=:commodity AND lower(m.state)=lower(:state) AND
        (CAST(:variety AS uuid) IS NULL OR m.variety_id=:variety)
        AND (CAST(:grade AS text) IS NULL OR lower(m.grade)=lower(:grade))
        AND m.observed_on BETWEEN :earliest AND :today AND m.quality_flag='VALID'
      """,
        commodity=commodity_id,
        state=area["state"],
        district=area["district"],
        office=area["office_name"],
        variety=variety_id,
        grade=grade,
        earliest=today - timedelta(days=history_days),
        today=today,
    )
    return {
        **area,
        "commodity_id": commodity_id,
        "locality_id": locality_id,
        "unit": "paise/kg",
        **summarize(rows, today, recent_days, history_days, live_keys),
    }


def aliases(u: Uow) -> list[tuple[str, UUID]]:
    rows = u.all("""SELECT normalized_alias AS alias,commodity_id FROM commodity_aliases a
       JOIN commodities c ON c.id=a.commodity_id AND c.enabled
       UNION SELECT canonical_name,id FROM commodities WHERE enabled""")
    return [(row["alias"], row["commodity_id"]) for row in rows]
