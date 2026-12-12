"""Buyer-owned goals, private quotations and comparisons."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from adapters.access import database, principal, snapshot
from authorization.review import once
from commerce import comparisons, demand, procurement, quotes
from commerce.procurement import Revision
from shared.core import Body, Principal, Uow

router = APIRouter(tags=["Procurement"])


class Clone(Body):
    expected_revision: Revision


@router.get("/buyer/goals")
def goals(
    limit: int = Query(50, ge=1, le=100),
    cursor: UUID | None = None,
    p: Principal = Depends(principal),
    u: Uow = Depends(snapshot, scope="function"),
) -> procurement.Row:
    return procurement.goals(u, p, limit, cursor)


@router.post("/buyer/goals")
def create(
    data: procurement.GoalInput,
    key: str = Header(alias="Idempotency-Key"),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> procurement.Row:
    return once(
        u, p, key, "CREATE_GOAL", data.model_dump(mode="json"), lambda: procurement.create(u, p, data)
    )


@router.get("/buyer/goals/{id}")
def goal(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> procurement.Row:
    return procurement.get_goal(u, p, id)


@router.patch("/buyer/goals/{id}")
def edit(
    id: UUID, data: procurement.GoalPatch, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> procurement.Row:
    return procurement.patch(u, p, id, data)


@router.post("/buyer/goals/{id}/clone")
def clone(
    id: UUID,
    data: Clone,
    key: str = Header(alias="Idempotency-Key"),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> procurement.Row:
    return once(
        u,
        p,
        key,
        "CLONE_GOAL",
        {"id": id, "revision": data.expected_revision},
        lambda: procurement.clone(u, p, id, data.expected_revision),
    )


@router.get("/buyer/goals/{id}/progress")
def progress(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> procurement.Row:
    return dict(procurement.get_goal(u, p, id)["progress"])


@router.post("/buyer/goals/{id}/plan")
def plan(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> procurement.Row:
    return procurement.plan(u, p, id)


class Recovery(Body):
    expected_revision: Revision
    patch: procurement.GoalInput


@router.post("/buyer/goals/{id}/recovery-preview")
def preview(
    id: UUID, data: Recovery, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> procurement.Row:
    patch = procurement.GoalPatch.model_validate(
        {"expected_revision": data.expected_revision, **data.patch.model_dump(exclude_unset=True)}
    )
    return procurement.preview(u, p, id, patch)


@router.get("/buyer/quotes")
def batches(
    limit: int = Query(50, ge=1, le=100),
    cursor: UUID | None = None,
    p: Principal = Depends(principal),
    u: Uow = Depends(snapshot, scope="function"),
) -> procurement.Row:
    return quotes.batches(u, p, limit, cursor)


@router.post("/buyer/quotes")
def batch(
    data: quotes.BatchInput,
    key: str = Header(alias="Idempotency-Key"),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> procurement.Row:
    return once(
        u, p, key, "CREATE_QUOTE_BATCH", data.model_dump(mode="json"), lambda: quotes.create(u, p, data)
    )


@router.get("/buyer/quotes/{id}")
def quote(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> procurement.Row:
    return quotes.get(u, p, id)


@router.patch("/buyer/quotes/{id}")
def edit_quote(
    id: UUID, data: quotes.Edit, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> procurement.Row:
    return quotes.patch(u, p, id, data)


@router.post("/buyer/quotes/{id}/confirm")
def confirm(
    id: UUID, data: quotes.Confirm, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> procurement.Row:
    return quotes.confirm(u, p, id, data)


@router.post("/buyer/quotes/{id}/plan")
def plan_quote(id: UUID, expected_version: int | None = Query(None, ge=1),
               p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> procurement.Row:
    return quotes.plan(u, p, id, expected_version)


class DiscardQuote(Body):
    expected_version: Revision


@router.post("/buyer/quotes/{id}/discard")
def discard_quote(id: UUID, data: DiscardQuote, p: Principal = Depends(principal),
                  u: Uow = Depends(database, scope="function")) -> procurement.Row:
    return quotes.discard(u,p,id,data.expected_version)


@router.post("/comparisons/{kind}")
def compare(
    kind: Literal["seller", "buyer"], data: comparisons.Comparison, p: Principal = Depends(principal)
) -> procurement.Row:
    return comparisons.compare(p, kind, data)


handlers = demand.handlers


@router.post("/buyer/demand-review")
def publish_demand(
    data: demand.DemandInput, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> procurement.Row:
    return demand.publish(u, p, data)


@router.post("/demands/{id}/close-review")
def close_demand(
    id: UUID, data: Clone, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> procurement.Row:
    return demand.close(u, p, id, data.expected_revision)


@router.get("/buyer/demands")
def own_demands(
    commodity_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    cursor: UUID | None = None,
    p: Principal = Depends(principal),
    u: Uow = Depends(snapshot, scope="function"),
) -> procurement.Row:
    return demand.browse(u, p, limit, cursor, own=True, commodity_id=commodity_id)


@router.get("/marketplace/demands")
def public_demands(
    commodity_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    cursor: UUID | None = None,
    p: Principal = Depends(principal),
    u: Uow = Depends(snapshot, scope="function"),
) -> procurement.Row:
    return demand.browse(u, p, limit, cursor, commodity_id=commodity_id)


@router.get("/seller/opportunities")
def opportunities(
    commodity_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    cursor: UUID | None = None,
    p: Principal = Depends(principal),
    u: Uow = Depends(snapshot, scope="function"),
) -> procurement.Row:
    return demand.browse(u, p, limit, cursor, opportunities=True, commodity_id=commodity_id)
