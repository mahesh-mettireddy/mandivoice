"""Values shared by the six application packages. No framework or persistence access."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from hashlib import sha256
import json
from typing import Annotated, Any, Literal, NewType, Protocol
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

MAX_QTY_KG = MAX_RATE_PAISE = 1_000_000
MAX_MONEY_PAISE = 1_000_000_000_000
Qty = Annotated[int, Field(strict=True, ge=1, le=MAX_QTY_KG)]
Rate = Annotated[int, Field(strict=True, ge=1, le=MAX_RATE_PAISE)]
Money = Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY_PAISE)]

ListingId = NewType("ListingId", UUID)
QuoteId = NewType("QuoteId", UUID)
GoalId = NewType("GoalId", UUID)
OfferId = NewType("OfferId", UUID)
ProposalId = NewType("ProposalId", UUID)

class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

class Target(Body):
    kind: Literal["LISTING","QUOTE","GOAL","OFFER","PROPOSAL","DRAFT","DEMAND"]
    id: UUID

@dataclass(frozen=True)
class Principal:
    user_id: UUID
    role: str
    session_id: UUID

class Fault(Exception):
    def __init__(self,code:str,status:int=422,detail:dict[str,Any]|None=None):
        self.code=code
        self.status=status
        self.detail=detail
        super().__init__(code)

def require(condition:object, code:str="INVALID",status:int=422,detail:dict[str,Any]|None=None)->None:
    if not condition:
        raise Fault(code,status,detail)

def goods_total(qty_kg: int, rate_paise_per_kg: int) -> int:
    """Value whole kilograms at an integer paise-per-kilogram rate."""
    require(type(qty_kg) is int and 1 <= qty_kg <= MAX_QTY_KG, "INVALID_QUANTITY")
    require(type(rate_paise_per_kg) is int and 1 <= rate_paise_per_kg <= MAX_RATE_PAISE, "INVALID_RATE")
    total = qty_kg * rate_paise_per_kg
    require(total <= MAX_MONEY_PAISE, "AMOUNT_LIMIT")
    return total

class Uow(Protocol):
    def one(self,sql:str,**params:Any)->dict[str,Any]|None: ...
    def all(self,sql:str,**params:Any)->list[dict[str,Any]]: ...
    def run(self,sql:str,**params:Any)->int: ...
    def now(self)->datetime: ...
    def savepoint(self)->AbstractContextManager[Any]: ...

def _value(v:Any)->Any:
    if isinstance(v,datetime):
        require(v.tzinfo is not None)
        return v.astimezone(timezone.utc).isoformat()
    if isinstance(v,date): return v.isoformat()
    if isinstance(v,UUID): return str(v)
    if isinstance(v,Enum): return v.value
    if isinstance(v,BaseModel): return v.model_dump(mode="json")
    raise TypeError(type(v).__name__)

def canonical(value:Any)->str:
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=_value,allow_nan=False)

def digest(value:Any)->str:
    return sha256(canonical(value).encode()).hexdigest()
