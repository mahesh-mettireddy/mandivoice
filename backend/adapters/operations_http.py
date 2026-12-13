"""No private payloads in administrative response schemas."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from adapters.access import database, principal
from operations import read_models as service
from shared.core import Principal, Uow

router = APIRouter(tags=["Activity"])

@router.get("/activity")
def activity(cursor:UUID|None=None,limit:int=Query(50,ge=1,le=100),p:Principal=Depends(principal),u:Uow=Depends(database, scope="function")):
    return service.activity(u,p,cursor,limit)

@router.get("/history")
def history(cursor:UUID|None=None,limit:int=Query(50,ge=1,le=100),p:Principal=Depends(principal),u:Uow=Depends(database, scope="function")):
    return service.history(u,p,cursor,limit)

@router.get("/history/timeline")
def timeline(category:Literal["ALL","CONVERSATION","OFFER","DECISION","AGREEMENT"]="ALL",
             q:str=Query("",max_length=200),cursor:UUID|None=None,limit:int=Query(25,ge=1,le=100),
             p:Principal=Depends(principal),u:Uow=Depends(database, scope="function")):
    return service.timeline(u,p,cursor,limit,category,q)

@router.get("/admin/stats")
def stats(p:Principal=Depends(principal),u:Uow=Depends(database, scope="function")):
    return service.stats(u,p)

@router.get("/admin/requests")
def requests(cursor:UUID|None=None,limit:int=Query(50,ge=1,le=100),p:Principal=Depends(principal),u:Uow=Depends(database, scope="function")):
    return service.requests(u,p,cursor,limit)

@router.get("/admin/providers")
def providers(p:Principal=Depends(principal),u:Uow=Depends(database, scope="function")):
    return service.providers(u,p)


@router.get("/seller/earnings")
def earnings(p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")):
    return service.earnings(u, p)
