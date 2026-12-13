"""PostgreSQL M03 conversation ownership, idempotent turn claim and generation checks.

Only conversations serialize inference *persistence*. No connection spans an upstream call.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID

from intelligence.contracts import (
    PROMPT_VERSION,
    REGISTRY,
    AgentTurnResult,
    Answer,
    AudioInput,
    Locale,
    Task,
    TurnRequest,
)
from intelligence.history import check_dialogue, history_days, safe_visible
from shared.core import Fault, Principal, Uow, canonical, digest, require

Row = dict[str, Any]


@dataclass(frozen=True)
class Claim:
    turn_id: UUID
    generation: int
    task: Task | None
    locale: Locale
    request: TurnRequest


def session(u: Uow, p: Principal) -> None:
    require(p.role in REGISTRY, "WISHU_ROLE", 403)
    require(
        u.one(
            """SELECT 1 FROM sessions s JOIN users a ON s.user_id=a.id
        WHERE s.id=:sid AND s.user_id=:actor AND a.enabled AND a.role=:role
        AND s.revoked_at IS NULL AND s.expires_at>clock_timestamp()""",
            actor=p.user_id,
            sid=p.session_id,
            role=p.role,
        ),
        "SESSION_EXPIRED",
        401,
    )


def owned(u: Uow, p: Principal, task: Task) -> Task:
    read = {
        "GOAL": (
            "BUYER",
            "SELECT revision FROM buyer_goals WHERE id=:id AND buyer_id=:actor AND status<>'CLOSED'",
        ),
        "PRODUCE_DRAFT": (
            "SELLER",
            "SELECT version AS revision FROM produce_drafts WHERE id=:id AND seller_id=:actor AND state='DRAFT'",
        ),
        "QUOTE_BATCH": (
            "BUYER",
            "SELECT version AS revision FROM quote_batches WHERE id=:id AND buyer_id=:actor AND status<>'DISCARDED'",
        ),
    }
    role, sql = read[task.kind]
    if p.role != role or not (row := u.one(sql, id=task.id, actor=p.user_id)):
        raise Fault("NOT_FOUND", 404)
    return task.model_copy(update={"revision": row["revision"]})


def active_task(u: Uow, p: Principal, c: Row) -> Task | None:
    if not c["active_task_id"]:
        return None
    try:
        return owned(u, p, Task(kind=c["active_task_kind"], id=c["active_task_id"], revision=1))
    except Fault as exc:
        if exc.status == 404:
            return None
        raise


def tasks(u: Uow, p: Principal, cursor: UUID | None = None) -> Row:
    session(u, p)
    c = u.one("SELECT * FROM conversations WHERE user_id=:actor", actor=p.user_id)
    if p.role == "SELLER":
        sql = "SELECT 'PRODUCE_DRAFT' kind,id,version revision FROM produce_drafts WHERE seller_id=:actor AND state='DRAFT'"
    else:
        sql = """SELECT 'GOAL' kind,id,revision FROM buyer_goals WHERE buyer_id=:actor AND status<>'CLOSED'
               UNION ALL SELECT 'QUOTE_BATCH',id,version FROM quote_batches WHERE buyer_id=:actor AND status<>'DISCARDED'"""
    items = u.all(
        "SELECT * FROM ("
        + sql
        + ") AS owned WHERE CAST(:cursor AS uuid) IS NULL OR id>:cursor ORDER BY id LIMIT 101",
        actor=p.user_id,
        cursor=cursor,
    )
    return {
        "generation": c["generation"] if c else 0,
        "conversation_id": c["id"] if c else None,
        "active_task": active_task(u, p, c) if c else None,
        "items": items[:100],
        "next_cursor": items[99]["id"] if len(items) > 100 else None,
    }


def lock_owner(u: Uow, p: Principal) -> Row:
    session(u, p)
    u.run(
        "INSERT INTO conversations(user_id) VALUES (:actor) ON CONFLICT(user_id) DO NOTHING", actor=p.user_id
    )
    c = u.one("SELECT * FROM conversations WHERE user_id=:actor FOR NO KEY UPDATE", actor=p.user_id)
    if not c:
        raise Fault("CONVERSATION_UNAVAILABLE", 503)
    u.run(
        """UPDATE turns SET status=CASE WHEN status='RUNNING' THEN 'FAILED' ELSE status END,
          context_ref=CASE WHEN modality IN ('TEXT','AUDIO') AND history_deleted_at IS NULL
            AND history_expires_at>clock_timestamp() AND safe_result->'result' IS NOT NULL
            AND NOT (coalesce(context_ref,'{}'::jsonb) ? 'snapshot') THEN
              coalesce(context_ref,'{}'::jsonb) || jsonb_build_object('snapshot',jsonb_build_object(
                'cards',safe_result#>'{result,cards}','task_ref',safe_result#>'{result,task_ref}',
                'outcome',safe_result#>'{result,outcome}')) ELSE context_ref END,
          safe_result=NULL, error_code=CASE WHEN status='RUNNING' THEN 'EXPIRED' ELSE error_code END
          WHERE actor_id=:actor AND modality IS DISTINCT FROM 'VOICE_DECISION' AND expires_at<=clock_timestamp()
          AND (safe_result IS NOT NULL OR status='RUNNING')""",
        actor=p.user_id,
    )
    u.run(
        """UPDATE turns SET original_text=NULL,provider_transcript=NULL,corrected_text=NULL,
              response_text=NULL,context_ref=NULL,safe_result=NULL,history_deleted_at=clock_timestamp()
              WHERE actor_id=:actor AND modality IN ('TEXT','AUDIO') AND history_deleted_at IS NULL
                    AND history_expires_at<=clock_timestamp()""",
        actor=p.user_id,
    )
    return c


def supersede(u: Uow, p: Principal, c: Row) -> None:
    u.run(
        """UPDATE turns SET status='CANCELLED',error_code='CANCELLED'
        WHERE actor_id=:actor AND id=:active AND status='RUNNING'""",
        actor=p.user_id,
        active=c["active_turn_id"],
    )


def resume(u: Uow, p: Principal, task: Task) -> Row:
    c = lock_owner(u, p)
    require(owned(u, p, task) == task, "STALE_TASK", 409)
    supersede(u, p, c)
    u.run(
        """UPDATE conversations SET generation=generation+1,version=version+1,
        active_task_kind=:kind,active_task_id=:task,active_turn_id=NULL WHERE id=:id""",
        kind=task.kind,
        task=task.id,
        id=c["id"],
    )
    return tasks(u, p)


def result(turn: Row) -> AgentTurnResult:
    if turn.get("history_deleted_at") is not None:
        raise Fault("HISTORY_CLEARED", 410)
    if turn["safe_result"]:
        return AgentTurnResult.model_validate(turn["safe_result"]["result"])
    status = turn["status"]
    if status == "COMPLETED":
        snapshot = (turn.get("context_ref") or {}).get("snapshot") or {}
        return AgentTurnResult(
            client_turn_id=turn["client_turn_id"], generation=turn["generation"], request_id=turn["id"],
            outcome=snapshot.get("outcome") or "INFORMATION", error_code="REPLAY_EXPIRED",
            text={"hi": "पूरा हुआ। विवरण के लिए इतिहास देखें।",
                  "te": "పూర్తయింది. వివరాల కోసం చరిత్ర చూడండి."}.get(
                      turn.get("locale") or "en", "Completed. Replay expired. Check history for details."),
        )
    outcome: Literal["CANCELLED","EXECUTION_STATUS","FAILED"] = (
        "CANCELLED" if status == "CANCELLED" else "EXECUTION_STATUS" if status == "RUNNING" else "FAILED"
    )
    return AgentTurnResult(
        client_turn_id=turn["client_turn_id"],
        generation=turn["generation"],
        request_id=turn["id"],
        outcome=outcome,
        text={
            "EXECUTION_STATUS": "Processing.",
            "FAILED": "Turn unavailable. Check your saved task.",
            "CANCELLED": "Cancelled.",
        }[outcome],
        error_code=turn["error_code"],
    )


def lookup(u: Uow, p: Principal, key: UUID) -> Row:
    turn = u.one(
        "SELECT * FROM turns WHERE actor_id=:actor AND client_turn_id=:key", actor=p.user_id, key=key
    )
    if not turn:
        raise Fault("NOT_FOUND", 404)
    return turn


def status(u: Uow, p: Principal, key: UUID, cancel: bool = False) -> AgentTurnResult:
    c = lock_owner(u, p)
    if cancel:
        # Serialize cancellation against claim even when the POST is still uploading.
        u.run("""INSERT INTO turns(conversation_id,actor_id,client_turn_id,generation,request_hash,
                 status,expires_at,prompt_version,error_code)
                 VALUES(:cid,:actor,:key,:gen,:hash,'CANCELLED',clock_timestamp()+interval '20 seconds',
                 :prompt,'CANCELLED_BEFORE_CLAIM') ON CONFLICT(actor_id,client_turn_id) DO NOTHING""",
              cid=c["id"],actor=p.user_id,key=key,gen=c["generation"],hash=digest(key),prompt=PROMPT_VERSION)
    turn = lookup(u, p, key)
    if cancel and turn["status"] == "RUNNING" and turn["id"] == c["active_turn_id"]:
        supersede(u, p, c)
        u.run(
            """UPDATE conversations SET active_turn_id=NULL,generation=generation+1,version=version+1
                 WHERE id=:id""",
            id=c["id"],
        )
        turn = lookup(u, p, key)
    return result(turn)


def claim(u: Uow, p: Principal, r: TurnRequest, audio: AudioInput | None) -> Claim | AgentTurnResult:
    require((r.modality == "AUDIO") == bool(audio), "INVALID_MODALITY")
    if r.text is not None:
        check_dialogue(r.text)
    h = digest(
        {
            "request": r.model_dump(mode="json", exclude={"request_id"}),
            "v": 1,
            "audio": hashlib.sha256(audio.data).hexdigest() if audio else None,
            "mime": audio.mime if audio else None,
        }
    )
    c = lock_owner(u, p)
    prior = u.one(
        "SELECT * FROM turns WHERE actor_id=:actor AND client_turn_id=:key",
        actor=p.user_id,
        key=r.client_turn_id,
    )
    if prior:
        if prior["error_code"] == "CANCELLED_BEFORE_CLAIM":
            return result(prior)
        require(h == prior["request_hash"], "TURN_KEY_CONFLICT", 409)
        return result(prior)
    require(r.conversation_id in (None, c["id"]), "NOT_FOUND", 404)
    require(r.expected_generation in (None, c["generation"]), "STALE_GENERATION", 409)
    task = active_task(u, p, c)
    if r.task_ref:
        require(owned(u, p, r.task_ref) == r.task_ref, "STALE_TASK", 409)
        require(task in (None, r.task_ref), "RESUME_TASK_FIRST", 409)
        task = r.task_ref
    prof = u.one("SELECT language FROM profiles WHERE user_id=:actor", actor=p.user_id)
    if not prof:
        raise Fault("PROFILE_REQUIRED", 403)
    locale = r.locale_hint or prof["language"]
    context = task.model_dump(mode="json") if task else {}
    if r.ui_context:
        context["selection"] = r.ui_context.model_dump(mode="json", exclude_none=True)
    if r.correction_of:
        source = lookup(u, p, r.correction_of)
        require(
            source["modality"] == "AUDIO"
            and source["provider_transcript"]
            and source["history_deleted_at"] is None
            and source["history_expires_at"] > u.now(),
            "TRANSCRIPT_UNAVAILABLE",
            404,
        )
        source_result = (source["safe_result"] or {}).get("result", {})
        require(source_result.get("outcome") in {"INFORMATION","CLARIFICATION","FAILED"}
                and source["generation"] == c["generation"], "RESUME_TASK_FIRST",409)
        if r.modality == "AUDIO":
            prior_context = source["context_ref"] or {}
            require(source_result.get("outcome") == "CLARIFICATION"
                    and source["expires_at"] > u.now() and source["locale"] == locale
                    and all(prior_context.get(k) == context.get(k) for k in ("id","kind","revision","selection")),
                    "RESUME_TASK_FIRST", 409)
        context["correction_of"] = str(r.correction_of)
    supersede(u, p, c)
    generation = c["generation"] + 1
    turn = u.one(
        """INSERT INTO turns(conversation_id,actor_id,client_turn_id,generation,request_hash,target_kind,target_id,
               expected_revision,status,expires_at,prompt_version,modality,locale,original_text,corrected_text,
               context_ref,history_expires_at)
               VALUES (:cid,:actor,:key,:gen,:h,:kind,:task,:rev,'RUNNING',clock_timestamp()+interval '20 seconds',:prompt,
               :modality,:locale,:original,:correction,CAST(:context AS jsonb),:history_expiry)
               RETURNING id""",
        cid=c["id"],
        actor=p.user_id,
        key=r.client_turn_id,
        gen=generation,
        h=h,
        kind=task.kind if task else None,
        task=task.id if task else None,
        rev=task.revision if task else None,
        prompt=PROMPT_VERSION,
        modality=r.modality,
        locale=locale,
        original=None if r.correction_of else r.text,
        correction=r.text if r.correction_of else None,
        context=canonical(context),
        history_expiry=u.now() + timedelta(days=history_days()),
    )
    if not turn:
        raise Fault("TURN_UNAVAILABLE", 503)
    u.run(
        """UPDATE conversations SET generation=:gen,version=version+1,active_turn_id=:turn WHERE id=:id""",
        gen=generation,
        turn=turn["id"],
        id=c["id"],
    )
    return Claim(turn["id"], generation, task, locale, r)


def generation_check(u: Uow, p: Principal, t: Claim) -> AgentTurnResult | None:
    c = lock_owner(u, p)
    turn = lookup(u, p, t.request.client_turn_id)
    if turn["status"] != "RUNNING":
        return result(turn)
    require(c["active_turn_id"] == t.turn_id and c["generation"] == t.generation, "STALE_GENERATION", 409)
    return None


def save(
    u: Uow, p: Principal, t: Claim, answer: Answer, can_speak: bool, provider_transcript: str | None = None
) -> AgentTurnResult:
    # Same transaction as generation_check and any draft/proposal creation.
    session(u, p)
    response = AgentTurnResult(
        **answer.model_dump(),
        client_turn_id=t.request.client_turn_id,
        generation=t.generation,
        request_id=t.request.request_id,
        speech_status="AVAILABLE"
        if can_speak and answer.outcome != "FAILED" and len(answer.text)<=2000
        else "NOT_REQUESTED",
    )
    if answer.task_ref:
        u.run(
            """UPDATE conversations SET active_task_kind=:kind,active_task_id=:task WHERE user_id=:actor""",
            kind=answer.task_ref.kind,
            task=answer.task_ref.id,
            actor=p.user_id,
        )
    record = canonical({"result": response, "locale": t.locale})
    n = u.run(
        """UPDATE turns SET status=:state,safe_result=CAST(:record AS jsonb),error_code=:error,expires_at=:expiry,
        context_ref=coalesce(context_ref,'{}'::jsonb) || jsonb_build_object('snapshot',CAST(:snapshot AS jsonb)),
        response_text=:response,provider_transcript=:transcript
        WHERE id=:turn AND actor_id=:actor AND generation=:gen AND status='RUNNING' AND expires_at>clock_timestamp()
        AND history_deleted_at IS NULL AND history_expires_at>clock_timestamp()""",
        state="FAILED" if answer.outcome == "FAILED" else "COMPLETED",
        record=record,
        snapshot=canonical(response.model_dump(mode="json",include={"cards","task_ref","outcome"})),
        error=answer.error_code,
        response=safe_visible(answer.text),
        transcript=safe_visible(provider_transcript) if provider_transcript else None,
        expiry=u.now() + timedelta(minutes=5 if answer.transcript else 30),
        turn=t.turn_id,
        actor=p.user_id,
        gen=t.generation,
    )
    require(n == 1, "EXPIRED_TURN", 409)
    return response


# Bound optional prompt history independently of the current user input. UTF-8 bytes
# are a conservative upper bound for a byte-fallback tokenizer, not provider usage.
HISTORY_CONTEXT_BYTES = 512


def bounded_context(u: Uow, p: Principal, task: Task | None) -> Row:
    """Only actor-owned status context. Never send old deal text or private caps."""
    session(u, p)
    profile = u.one("SELECT preferences FROM profiles WHERE user_id=:actor", actor=p.user_id)
    style = profile["preferences"].get("communication_style") if profile else None
    recent = []
    if task is not None:
        task = owned(u, p, task)
        recent = u.all(
            """SELECT locale,status FROM turns WHERE actor_id=:actor AND target_kind=:kind AND target_id=:task
               AND expected_revision=:rev AND status IN ('COMPLETED','FAILED','CANCELLED')
               AND history_deleted_at IS NULL AND history_expires_at>clock_timestamp()
               ORDER BY created_at DESC,id DESC LIMIT 4""",
            actor=p.user_id,
            kind=task.kind,
            task=task.id,
            rev=task.revision,
        )
    context: Row = {
        "recent_statuses": recent,
        "communication_style": safe_visible(style)[:100] if isinstance(style, str) else None,
    }
    while recent and len(canonical(context).encode("utf-8")) > HISTORY_CONTEXT_BYTES:
        recent.pop()
    if len(canonical(context).encode("utf-8")) > HISTORY_CONTEXT_BYTES:
        context["communication_style"] = None
    return context
