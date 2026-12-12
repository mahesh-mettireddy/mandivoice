"""Participant reads and preparation of a human review."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query

from adapters.access import principal, snapshot
from commerce import agreements as service
from operations.read_models import history as orders
from shared.core import Principal, Uow

router = APIRouter(tags=["Agreements"])


@router.post("/buyer/goals/{id}/partial-consent-review")
def grant(
    id: UUID, data: service.GoalTerms, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> service.Row:
    return service.request_consent(u, p, id, data)


@router.post("/buyer/goals/{id}/offer-review")
def linked(
    id: UUID, data: service.GoalOffer, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> service.Row:
    return service.linked(u, p, id, data)


@router.post("/offers/standalone-review")
def standalone(
    data: service.Independent, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> service.Row:
    return service.standalone(u, p, data)


@router.get("/offers")
def offers(
    cursor: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    p: Principal = Depends(principal),
    u: Uow = Depends(snapshot, scope="function"),
) -> service.Row:
    return service.list_offers(u, p, cursor, limit)


@router.get("/offers/{id}")
def get(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> service.Row:
    return service.thread(u, p, id)


@router.post("/offers/{id}/counter-review")
def counter(
    id: UUID, data: service.Counter, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
) -> service.Row:
    return service.counter(u, p, id, data)


def review_route(path: str, action: str) -> None:
    def prepare(
        id: UUID, data: service.Existing, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")
    ) -> service.Row:
        return service.review(u, p, id, data, action)

    router.add_api_route("/offers/{id}/" + path, prepare, methods=["POST"], name=action.lower())


review_route("partial-consent-review", "PARTIAL_CONSENT")
review_route("approval-review", "APPROVE_OFFER")
review_route("reject-review", "REJECT_OFFER")
review_route("withdraw-review", "WITHDRAW_OFFER")


@router.get("/agreements/{id}")
def receipt(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> service.Row:
    return service.receipt(u, p, id)


@router.get("/agreements")
def agreements(cursor: UUID | None = None, limit: int = Query(50, ge=1, le=100),
               p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> service.Row:
    return orders(u, p, cursor, limit)
