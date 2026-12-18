"""Market and supply HTTP routes."""

import asyncio
import os
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Header, Query
from fastapi.concurrency import run_in_threadpool

from adapters.access import Sql, database, engine, principal, snapshot
from adapters.ai_provider import market_live_enabled
from adapters.farmer_data import OFFICIAL_SOURCE, AgmarknetOfficial, ingest
from authorization.review import Handler, once
from commerce import supply
from market import reference
from shared.core import Principal, Uow

router = APIRouter(tags=["Market and supply"])
handlers = {
    kind: Handler(supply.lock, supply.valid, supply.execute)
    for kind in ("PUBLISH_LISTING", "CLOSE_LISTING", "REPLACE_LISTING", "RENEW_LISTING")
}


@router.get("/commodities")
def commodities(
    query: str = Query("", max_length=100),
    cursor: int = Query(0, ge=0, le=10000),
    limit: int = Query(100, ge=1, le=100),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> reference.Record:
    return reference.catalogue(u, query, cursor, limit)


# Per-process throttle; only public commodity and state go to the configured market provider.
_attempts: dict[tuple[UUID, str], float] = {}


def _cached(
    commodity_id: UUID,
    locality_id: UUID,
    variety_id: UUID | None,
    grade: str | None,
    rows: list[reference.Record] | None = None,
) -> reference.Record:
    with engine.begin() as conn:
        u = Sql(conn)
        live_keys = ingest(u, rows, datetime.now(UTC), OFFICIAL_SOURCE) if rows else frozenset()
        return reference.reference(
            u,
            commodity_id,
            locality_id,
            variety_id,
            grade,
            recent_days=int(os.environ.get("MARKET_RECENT_DAYS", "3")),
            history_days=int(os.environ.get("MARKET_HISTORY_DAYS", "30")),
            live_keys=live_keys,
        )


@router.get("/market/references")
async def references(
    commodity_id: UUID,
    locality_id: UUID,
    variety_id: UUID | None = None,
    grade: str | None = Query(None, max_length=80),
    p: Principal = Depends(principal),
) -> reference.Record:
    return await market_data(commodity_id, locality_id, variety_id, grade)


async def market_data(
    commodity_id: UUID, locality_id: UUID, variety_id: UUID | None = None, grade: str | None = None,
) -> reference.Record:
    args = (commodity_id, locality_id, variety_id, grade)
    existing = await run_in_threadpool(_cached, *args)
    if existing["kind"] == "RECENT_CACHED":
        return existing
    if not market_live_enabled():
        return {**existing, "refresh": "DISABLED"}
    key = (commodity_id, existing["state"])
    now = monotonic()
    if _attempts.get(key, 0) > now:
        return {**existing, "refresh": "RETRY_LATER"}
    if len(_attempts) >= 512:
        del _attempts[next(iter(_attempts))]
    _attempts[key] = now + 60
    # No open transaction or checked-out connection across network I/O.
    try:
        provider: reference.MarketDataPort = AgmarknetOfficial()
        from intelligence.telemetry import measure
        with measure(provider):
            async with asyncio.timeout(3):
                rows = await provider.fetch(existing["commodity"], existing["state"])
    except (TimeoutError, httpx.HTTPError, ValueError):
        return {**existing, "refresh": "UNAVAILABLE"}
    if not rows:
        return {**existing, "refresh": "NO_REPORTS"}
    return await run_in_threadpool(_cached, *args, rows)


@router.post("/seller/drafts")
def draft(
    data: supply.DraftFields,
    key: str = Header(alias="Idempotency-Key"),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> reference.Record:
    return once(u, p, key, "CREATE_DRAFT", data.model_dump(mode="json"), lambda: supply.draft(u, p, data))


@router.get("/seller/drafts")
def drafts(
    cursor: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> reference.Record:
    return supply.drafts(u, p, cursor, limit)


@router.patch("/seller/drafts/{id}")
def patch(
    id: UUID, data: supply.DraftPatch, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> reference.Record:
    return supply.patch(u, p, id, data)


@router.post("/seller/drafts/{id}/publication-review")
def publish(
    id: UUID, data: supply.Review, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> reference.Record:
    return supply.publish(u, p, id, data)


@router.get("/seller/listings")
def owned(
    cursor: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> reference.Record:
    return supply.listings(u, p, True, cursor=cursor, limit=limit)


@router.get("/marketplace/listings")
def search(
    commodity_id: UUID | None = None,
    locality_id: UUID | None = None,
    variety_id: UUID | None = None,
    seller_id: UUID | None = None,
    cursor: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> reference.Record:
    return supply.listings(u, p, False, commodity_id, locality_id, variety_id, seller_id, cursor, limit)


@router.post("/listings/{id}/close-review")
def close(
    id: UUID, data: supply.Review, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> reference.Record:
    return supply.change(u, p, id, data)


@router.post("/listings/{id}/renew-review")
def renew(
    id: UUID, data: supply.Renew, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> reference.Record:
    return supply.change(u, p, id, data, "RENEW_LISTING")


@router.post("/listings/{id}/replace-review")
def replace(
    id: UUID, data: supply.Replace, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> reference.Record:
    return supply.change(u, p, id, data, "REPLACE_LISTING")
