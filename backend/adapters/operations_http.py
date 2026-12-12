"""No private payloads in administrative response schemas."""
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from adapters.access import database, principal
from operations import read_models as service
from shared.core import Principal, Uow

router = APIRouter(tags=["Activity"])

@router.get("/activity")
def activity(cursor:UUID|None=None,limit:int=Query(50,ge=1,le=100),p:Principal=Depends(principal),u:Uow=Depends(database)):
    return service.activity(u,p,cursor,limit)

@router.get("/history")
def history(cursor:UUID|None=None,limit:int=Query(50,ge=1,le=100),p:Principal=Depends(principal),u:Uow=Depends(database)):
    return service.history(u,p,cursor,limit)

@router.get("/admin/stats")
def stats(p:Principal=Depends(principal),u:Uow=Depends(database)):
    return service.stats(u,p)

@router.get("/admin/requests")
def requests(cursor:UUID|None=None,limit:int=Query(50,ge=1,le=100),p:Principal=Depends(principal),u:Uow=Depends(database)):
    return service.requests(u,p,cursor,limit)

@router.get("/admin/providers")
def providers(p:Principal=Depends(principal),u:Uow=Depends(database)):
    return service.providers(u,p)
