"""M04 ingestion adapter. Local seed is explicit, checksum-gated and repeatable."""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import logging
import os
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx
import yaml

from adapters.private_files import private_text
from market.reference import INDIA, Record, normalized, paise_per_kg
from shared.core import Uow, digest

ROOT = Path(__file__).resolve().parents[2]
MIRROR = "https://api.dharun.dev/v1/mandi"
OFFICIAL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
OFFICIAL_SOURCE = "Agmarknet (data.gov.in)"
SOURCE = "Agmarknet (data.gov.in) via api.dharun.dev"
UNIT = "INR/quintal"


def _omit_keyed_request(record: logging.LogRecord) -> bool:
    # HTTPX logs request URLs at INFO. data.gov.in authenticates via a query parameter.
    return OFFICIAL not in record.getMessage()


logging.getLogger("httpx").addFilter(_omit_keyed_request)


class AgmarknetOfficial:
    """Bounded state and commodity lookup on the approved data.gov.in resource."""

    async def fetch(self, commodity: str, state: str) -> list[Record]:
        if "AGMARKNET_API_KEY_FILE" in os.environ:
            if "AGMARKNET_API_KEY" in os.environ:
                raise ValueError("ambiguous market settings")
            key = private_text("AGMARKNET_API_KEY_FILE")
        else:
            key = os.getenv("AGMARKNET_API_KEY", "").strip()
        if not key:
            raise ValueError("market credential unavailable")
        params = {"api-key": key, "format": "json", "filters[state.keyword]": state,
                  "filters[commodity]": commodity, "limit": "500"}
        rows: list[Record] = []
        async with asyncio.timeout(3), httpx.AsyncClient(timeout=2.8, follow_redirects=False) as client:
            for offset in (0, 500):
                async with client.stream("GET", OFFICIAL, params={**params, "offset": str(offset)}) as response:
                    if not response.is_success:
                        raise ValueError("market provider unavailable")
                    data = bytearray()
                    async for part in response.aiter_bytes():
                        if len(data) + len(part) > 3_000_000:
                            raise ValueError("market response too large")
                        data.extend(part)
                body = json.loads(data, parse_float=Decimal)
                records = body.get("records") if isinstance(body, dict) else None
                if not isinstance(records, list) or len(records) > 500:
                    raise ValueError("invalid market response")
                for row in records:
                    if not isinstance(row, dict) or row.get("commodity") != commodity or row.get("state") != state:
                        continue
                    try:
                        reported = datetime.strptime(field(row, "arrival_date"), "%d/%m/%Y").date()
                    except ValueError:
                        continue
                    rows.append({**row, "date": reported.isoformat()})
                if len(records) < 500:
                    break
        return rows


def field(row: Record, key: str, optional: bool = False) -> str:
    x = row.get(key)
    if x is None and optional:
        return ""
    if not isinstance(x, str) or len(x) > 150 or not x.isprintable() or (not x.strip() and not optional):
        raise ValueError("bad observation field")
    return " ".join(x.split())


def parse(row: Record, timestamp: datetime) -> Record:
    # Both approved sources declare INR/quintal. Legacy snapshots omit the
    # row field, but explicit contradictory metadata must never be converted.
    for label in ("unit", "original_unit"):
        if label in row and row[label] != UNIT:
            raise ValueError("unsupported price unit")
    day = date.fromisoformat(field(row, "date"))
    if day > timestamp.astimezone(INDIA).date():
        raise ValueError("future observation")
    keys = {
        k: field(row, k, k in {"variety", "grade"})
        for k in ("state", "district", "market", "commodity", "variety", "grade")
    }
    raw = [Decimal(str(row[k + "_price"])) for k in ("min", "modal", "max")]
    if any(not v.is_finite() or v.as_tuple().exponent not in range(-8, 13) for v in raw):
        raise ValueError("bad precision")
    lo, modal, hi = map(paise_per_kg, raw)
    if not raw[0] <= raw[1] <= raw[2]:
        raise ValueError("inverted price range")
    return {
        **keys,
        "observed_on": str(day),
        "record_key": digest({**keys, "day": str(day)}),
        "low": lo,
        "modal": modal,
        "high": hi,
        "rmin": str(raw[0]),
        "rmodal": str(raw[1]),
        "rmax": str(raw[2]),
    }


def ingest(u: Uow, rows: list[Record], timestamp: datetime, source: str = SOURCE) -> frozenset[str]:
    values = {}
    for row in rows:
        try:
            obs = parse(row, timestamp)
        except (KeyError, ValueError, InvalidOperation, OverflowError):
            continue  # invalid source rows never contribute to a reference
        values[obs["record_key"]] = obs
    if not values:
        return frozenset()
    data = json.dumps(list(values.values()))
    u.run(
        """INSERT INTO varieties(commodity_id,name)
        SELECT DISTINCT c.id,r.variety FROM jsonb_to_recordset(CAST(:data AS jsonb))
          AS r(commodity text,variety text) JOIN commodities c ON c.canonical_name=r.commodity
        WHERE r.variety<>'' AND c.enabled ORDER BY 1,2 ON CONFLICT DO NOTHING""",
        data=data,
    )
    records = u.all(
        """
        INSERT INTO market_observations(source,source_record_key,market,state,district,commodity_id,
          variety_id,grade,observed_on,retrieved_at,original_unit,raw_min,raw_modal,raw_max,
          min_paise_per_kg,modal_paise_per_kg,max_paise_per_kg,source_uri,quality_flag)
        SELECT :source,r.record_key,r.market,r.state,r.district,c.id,v.id,nullif(r.grade,''),
          r.observed_on,:stamp,:unit,r.rmin,r.rmodal,r.rmax,r.low,r.modal,r.high,:uri,'VALID'
        FROM jsonb_to_recordset(CAST(:data AS jsonb)) AS r(
          commodity text,variety text,grade text,market text,state text,district text,
          observed_on date,record_key text,rmin numeric,rmodal numeric,rmax numeric,
          low bigint,modal bigint,high bigint)
        JOIN commodities c ON c.canonical_name=r.commodity AND c.enabled
        LEFT JOIN varieties v ON v.commodity_id=c.id AND v.name=r.variety
        ORDER BY r.record_key ON CONFLICT(source,source_record_key) DO UPDATE SET
          retrieved_at=excluded.retrieved_at,raw_min=excluded.raw_min,raw_modal=excluded.raw_modal,
          raw_max=excluded.raw_max,min_paise_per_kg=excluded.min_paise_per_kg,
          modal_paise_per_kg=excluded.modal_paise_per_kg,max_paise_per_kg=excluded.max_paise_per_kg
        WHERE market_observations.retrieved_at<excluded.retrieved_at
        RETURNING source_record_key
    """,
        data=data,
        stamp=timestamp,
        source=source,
        unit=UNIT,
        uri=OFFICIAL if source == OFFICIAL_SOURCE else MIRROR,
    )
    return frozenset(r["source_record_key"] for r in records)


def seed(u: Uow) -> int:
    catalogue = ROOT / "backend/app/resources/lexicon/commodities.yaml"
    names = yaml.safe_load(catalogue.read_text(encoding="utf8"))
    names.append({"name": "Rice", "en": ["processed rice", "rice"], "te": ["బియ్యం"], "hi": ["चावल"]})
    aliases = []
    for c in names:
        item = u.one(
            """INSERT INTO commodities(canonical_name,kind,enabled)
           VALUES (:name,'PRODUCE',true) ON CONFLICT(canonical_name) DO UPDATE SET canonical_name=excluded.canonical_name
           RETURNING id""",
            name=c["name"],
        )
        if item is None:
            raise RuntimeError("Missing commodity identifier")
        if c["name"] == "Rice":
            u.run(
                "INSERT INTO varieties(commodity_id,name) VALUES (:id,'Sona Masuri') ON CONFLICT DO NOTHING",
                id=item["id"],
            )
        for locale in ("en", "hi", "te"):
            for alias in set(c[locale] + ([c["name"]] if locale == "en" else [])):
                aliases.append({"id": str(item["id"]), "locale": locale, "alias": normalized(alias)})
    u.run(
        """INSERT INTO commodity_aliases(commodity_id,locale,normalized_alias)
            SELECT DISTINCT id,locale,alias FROM jsonb_to_recordset(CAST(:data AS jsonb))
              AS r(id uuid,locale text,alias text) WHERE NOT EXISTS (
              SELECT 1 FROM commodity_aliases a WHERE a.commodity_id=r.id AND a.locale=r.locale
              AND a.normalized_alias=r.alias) ON CONFLICT DO NOTHING""",
        data=json.dumps(aliases),
    )
    folder = ROOT / "data/snapshots"
    manifest = json.loads((folder / "manifest.json").read_bytes())
    data = (folder / manifest["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        raise ValueError("Market snapshot checksum mismatch")
    rows = [json.loads(line, parse_float=Decimal) for line in gzip.decompress(data).splitlines()]
    if len(rows) != manifest["rows"] or manifest["source"] != SOURCE:
        raise ValueError("Market provenance mismatch")
    return len(ingest(u, rows, datetime.fromisoformat(manifest["retrieved_at"])))


if __name__ == "__main__":
    from adapters.access import Sql, engine

    with engine.begin() as conn:
        print("Market observations inserted or updated", seed(Sql(conn)))
