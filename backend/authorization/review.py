"""M10 actor-owned review and durable command outcomes."""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID
import re

from pydantic import BaseModel

from authorization.spoken import assert_challenge
from shared.core import Fault, Principal, Uow, canonical, digest, require

Row = dict[str, Any]

@dataclass(frozen=True)
class Handler:
    lock: Callable[[Uow, Principal, Row], None]
    valid: Callable[[Uow, Principal, Row], bool]
    execute: Callable[[Uow, Principal, Row], Row]

HandlerMap = dict[str, Handler]

def event(u: Uow, actor_id: UUID, recipient_id: UUID, kind: str, entity_kind: str,
          entity_id: UUID, payload: Row, dedup_key: str) -> None:
    u.run("""INSERT INTO activity_events(event_type,actor_id,entity_kind,entity_id,recipient_id,safe_payload,dedup_key)
              VALUES(:kind,:actor,:entity,:id,:recipient,CAST(:payload AS jsonb),:key)
              ON CONFLICT (dedup_key) DO NOTHING""",
          kind=kind,actor=actor_id,entity=entity_kind,id=entity_id,recipient=recipient_id,
          payload=canonical(payload),key=dedup_key)

def view(row: Row, state: str) -> Row:
    return {"id":row["id"], "action": row["action_kind"], "canonical_display": row["canonical_payload"],
            "expected_versions": row["expected_versions"], "consequences":row["consequence_summary_key"],
            "hash":row["payload_hash"], "expires_at":row["expires_at"], "state":state}

def prepare(u: Uow, p: Principal, action: str, target_kind: str, target_id: UUID | None,
            payload: Row, versions: Row, *, listing_id: UUID | None = None, goal_id: UUID | None = None,
            offer_id: UUID | None = None, expires_at: datetime | None = None) -> Row:
    now=u.now()
    expiry=min(expires_at or now+timedelta(minutes=10),now+timedelta(minutes=10))
    require(expiry>now,"EXPIRED",409)
    h=digest({"schema":1,"actor":p.user_id,"action":action,"target_kind":target_kind,"target":target_id,
              "payload":payload,"versions":versions,"expiry":expiry})
    row=u.one("""INSERT INTO proposals(actor_id,action_kind,target_kind,target_id,listing_id,goal_id,offer_id,
                  canonical_payload,expected_versions,payload_hash,consequence_summary_key,expires_at)
                  VALUES(:actor,:action,:kind,:target,:lid,:gid,:oid,CAST(:body AS jsonb),CAST(:versions AS jsonb),
                  :hash,:consequence,:expiry) RETURNING *""",actor=p.user_id,action=action,kind=target_kind,target=target_id,
              lid=listing_id,gid=goal_id,oid=offer_id,body=canonical(payload),versions=canonical(versions),hash=h,
              consequence=action.lower(),expiry=expiry)
    assert row is not None
    return view(row,"PENDING")

def lookup(u: Uow,p: Principal,proposal_id: UUID,*,locked: bool=False) -> Row:
    sql="SELECT * FROM proposals WHERE id=:id AND actor_id=:actor"
    if locked:
        sql+=" FOR NO KEY UPDATE"
    row=u.one(sql,id=proposal_id,actor=p.user_id)
    if row is None:
        raise Fault("NOT_FOUND",404)
    return row

def effective(u: Uow,p: Principal,row: Row,handlers: HandlerMap) -> str:
    if row["state"]!="PENDING":
        return str(row["state"])
    if row["expires_at"]<=u.now():
        return "EXPIRED"
    handler=handlers.get(row["action_kind"])
    if handler is None:
        return "STALE"
    try:
        return "PENDING" if handler.valid(u,p,row) else "STALE"
    except Fault as problem:
        if problem.status in (403,404,409,422):
            return "STALE"
        raise

def _claim(u: Uow,p: Principal,key: str,action: str,payload: Row) -> Row | None:
    require(re.fullmatch(r"[A-Za-z0-9_-]{16,128}",key),"INVALID_IDEMPOTENCY_KEY")
    h=digest({"schema":1,"actor":p.user_id,"action":action,"body":payload})
    created=u.one("""INSERT INTO idempotency(actor_id,key,action_kind,request_hash)
                    VALUES(:actor,:key,:action,:hash) ON CONFLICT DO NOTHING RETURNING key""",
                  actor=p.user_id,key=key,action=action,hash=h)
    if created:
        return None
    row=u.one("SELECT request_hash,outcome FROM idempotency WHERE actor_id=:actor AND key=:key",actor=p.user_id,key=key)
    if row is None:
        raise Fault("RETRY",409)
    require(row["request_hash"]==h,"IDEMPOTENCY_MISMATCH",409)
    return dict(row["outcome"])

def _record(u: Uow,p: Principal,key: str,result: Row) -> None:
    u.run("""UPDATE idempotency SET result_code=:code,outcome=CAST(:body AS jsonb)
             WHERE actor_id=:actor AND key=:key""",code=result.get("status","OK"),body=canonical(result),actor=p.user_id,key=key)

def once(u: Uow,p: Principal,key: str,action: str,request: Row,fn: Callable[[],Any]) -> Row:
    prior=_claim(u,p,key,action,request)
    if prior is not None:
        return prior
    result=fn()
    if isinstance(result,BaseModel):
        result=result.model_dump(mode="json")
    _record(u,p,key,result)
    return dict(result)

def decide(u: Uow,p: Principal,id: UUID,key: str,decision: str,h: str,handlers: HandlerMap,
           *, voice_attempt: UUID | None = None) -> tuple[Row,bool]:
    require(decision in ("APPROVE", "REJECT"), "INVALID_DECISION")
    request = {"proposal":id,"decision":decision,"expected_hash":h}
    if voice_attempt is not None:
        request.update(voice_attempt=voice_attempt, session=p.session_id)
    prior=_claim(u,p,key,"DECIDE",request)
    if prior is not None:
        return prior,True
    row=lookup(u,p,id)
    require(h==row["payload_hash"],"REVIEW_CHANGED",409)
    handler=handlers.get(row["action_kind"])
    # Parent locks precede the proposal lock. Roll back effects on a known semantic failure.
    try:
        with u.savepoint():
            if row["state"]=="PENDING" and decision=="APPROVE" and handler is not None:
                handler.lock(u,p,row)
            row=lookup(u,p,id,locked=True)
            binding = row["voice_review"] or {}
            if voice_attempt is None:
                require(binding.get("phase") != "CAPTURED", "VOICE_CAPTURE_PENDING", 409)
            else:
                require(u.one("""SELECT id FROM turns WHERE actor_id=:actor AND voice_session_id=:session
                        AND target_id=:proposal AND id=:attempt AND status='RUNNING' AND voice_action_key=:key
                        AND voice_metadata->>'duplicate_audio'='false' AND expires_at>clock_timestamp()
                        AND locale=:locale AND locale=(SELECT language FROM profiles WHERE user_id=:actor)""",
                        actor=p.user_id, session=p.session_id, proposal=id, attempt=voice_attempt, key=key, locale=binding.get("locale")),
                        "VOICE_CHALLENGE_INACTIVE", 409)
                assert_challenge(binding, p, "CAPTURED", u.now(), h)
                require(binding.get("attempt")==str(voice_attempt) and row["state"]=="PENDING",
                        "VOICE_CHALLENGE_INACTIVE", 409)
            if row["execution_outcome"] is not None:
                outcome=dict(row["execution_outcome"])
                _record(u,p,key,outcome)
                return outcome,True
            if row["state"]!="PENDING":
                outcome={"status":row["state"]}
                state=row["state"]
            elif row["expires_at"]<=u.now():
                outcome={"status":"EXPIRED"}
                state="EXPIRED"
            else:
                require(u.one("""SELECT s.id FROM sessions s JOIN users a ON a.id=s.user_id
                            WHERE s.id=:id AND s.user_id=:actor AND s.revoked_at IS NULL
                            AND s.expires_at>clock_timestamp() AND a.enabled AND a.role=:role""",
                            id=p.session_id,actor=p.user_id,role=p.role),"UNAUTHORIZED",401)
                if decision=="REJECT":
                    outcome={"status":"REJECTED"}
                    state="REJECTED"
                else:
                    require(handler is not None and effective(u,p,row,handlers)=="PENDING","STALE",409)
                    assert handler is not None
                    outcome=handler.execute(u,p,row)
                    state="EXECUTED"
    except Fault as problem:
        if problem.code in {"VOICE_CHALLENGE_INACTIVE", "VOICE_CAPTURE_PENDING"} or problem.status not in (404,409,422):
            raise
        row=lookup(u,p,id,locked=True)
        if row["execution_outcome"] is not None:
            outcome=dict(row["execution_outcome"])
            _record(u,p,key,outcome)
            return outcome,True
        outcome={"status":"STALE","reason":"REVIEW_REQUIRED"}
        state="STALE"
    if row["offer_id"] is not None:
        outcome.setdefault("offer_id",row["offer_id"])
    u.run("""UPDATE proposals SET state=:state,execution_outcome=CAST(:body AS jsonb),voice_review=NULL,
             updated_at=clock_timestamp()
             WHERE id=:id""",id=id,state=state,body=canonical(outcome))
    _record(u,p,key,outcome)
    return outcome,False
