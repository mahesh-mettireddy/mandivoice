"""Transactions and replay reconciliation for authenticated human decisions."""
from random import uniform
from time import sleep
from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header, Response
from pydantic import Field
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from adapters import buyer_http, farmer_http
from adapters.access import Sql, engine, principal, snapshot
from authorization import review
from commerce.agreements import handlers as agreement_handlers, offer_state
from shared.core import Body, Fault, Principal, Uow

router = APIRouter(tags=["Human review"])
handlers = {**buyer_http.handlers, **farmer_http.handlers, **agreement_handlers}

class Decision(Body):
    decision: Literal["APPROVE","REJECT"]
    expected_hash: Annotated[str,Field(pattern=r"^[0-9a-f]{64}$")]

def reconcile(p:Principal,result:review.Row,replay:bool) -> review.Row:
    envelope = {"recorded_action_outcome":result,"current_offer_state":None,
                "current_state_status":"NOT_APPLICABLE","agreement_id":None,"replayed":replay}
    if oid := result.get("offer_id"):
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                state = offer_state(Sql(conn),p,UUID(str(oid)))
            envelope.update(current_offer_state=state,current_state_status="AVAILABLE",agreement_id=state.get("agreement_id"))
        except Fault as problem:
            if problem.status not in (403, 404, 409, 410):
                raise
            # Preserve only the already actor-scoped decision, never projection details.
            envelope["current_state_status"] = "UNAVAILABLE"
        except SQLAlchemyError:
            envelope["current_state_status"] = "UNKNOWN"
    return envelope

@router.get("/proposals/{id}")
def proposal(id:UUID,p:Principal=Depends(principal),u:Uow=Depends(snapshot, scope="function")):
    row = review.lookup(u,p,id)
    return review.view(row,review.effective(u,p,row,handlers))

@router.post("/proposals/{id}/decision")
def decide(id:UUID,data:Decision,response:Response,key:str=Header(alias="Idempotency-Key"),p:Principal=Depends(principal)):
    for attempt in range(3):
        try:
            with engine.begin() as conn:
                outcome,replayed = review.decide(Sql(conn),p,id,key,data.decision,data.expected_hash,handlers)
            break
        except DBAPIError as problem:
            if getattr(problem.orig,"sqlstate",None) not in ("40P01","40001"):
                raise
            if attempt == 2:
                raise Fault("RETRY",409) from problem
            sleep(uniform(0.02,0.08)*(attempt+1))
    if outcome["status"] in ("STALE","EXPIRED"):
        response.status_code = 409
    return reconcile(p,outcome,replayed)

@router.get("/actions/{key}")
def action(key:str,p:Principal=Depends(principal)):
    with engine.begin() as conn:
        row=Sql(conn).one("SELECT outcome FROM idempotency WHERE actor_id=:id AND key=:key",id=p.user_id,key=key)
    if not row or row["outcome"] is None:
        raise Fault("ACTION_UNKNOWN",404)
    return reconcile(p,row["outcome"],True)


@router.get("/reviews/recent")
def recent_reviews(p: Principal = Depends(principal), u: Uow = Depends(snapshot, scope="function")) -> review.Row:
    """Reload recovery references without exposing keys, challenges or recorded bytes."""
    rows = u.all(
        """SELECT id,action_kind AS action,updated_at,execution_outcome->>'status' AS outcome
           FROM proposals WHERE actor_id=:actor AND updated_at>clock_timestamp()-interval '24 hours'
           ORDER BY updated_at DESC,id DESC LIMIT 25""",
        actor=p.user_id,
    )
    return {"items": rows}


@router.get("/proposals/{id}/outcome")
def recorded_outcome(id: UUID, p: Principal = Depends(principal)) -> review.Row:
    with engine.begin() as conn:
        proposal = review.lookup(Sql(conn),p,id)
        result = proposal["execution_outcome"]
    if not result:
        raise Fault("ACTION_UNKNOWN", 404)
    return reconcile(p, result, True)
