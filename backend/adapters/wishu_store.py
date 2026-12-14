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
HISTORY_CONTEXT_BYTES = 8192


def _missing_task_fields(row: Row, kind: str) -> list[str]:
    if kind == "PRODUCE_DRAFT":
        checks = ("commodity_id", "qty_kg", "ask_rate_paise_per_kg", "ready_on", "available_until", "locality_id", "pickup_mode", "divisible")
        return [k for k in checks if row.get(k) is None]
    if kind == "GOAL":
        missing = [k for k in ("commodity_id", "qty_kg", "needed_by", "pickup_mode") if row.get(k) is None]
        if row.get("budget_mode") == "UNKNOWN":
            missing.append("budget_mode")
        if (row.get("locality_scope") or {}).get("mode", "UNKNOWN") == "UNKNOWN":
            missing.append("locality_scope")
        if (row.get("grade_policy") or {}).get("mode", "UNKNOWN") == "UNKNOWN":
            missing.append("grade_policy")
        if row.get("allow_multiple") is None:
            missing.append("allow_multiple")
        return missing
    return []


def task_context_data(u: Uow, p: Principal, task: Task) -> dict[str, Any]:
    task = owned(u, p, task)
    if task.kind == "PRODUCE_DRAFT":
        row = u.one(
            "SELECT state,fields FROM produce_drafts WHERE id=:id AND seller_id=:actor",
            id=task.id,
            actor=p.user_id,
        )
        if not row:
            raise Fault("NOT_FOUND", 404)
        f = row.get("fields") or {}
        cid = f.get("commodity_id")
        lid = f.get("locality_id")
        crop_row = u.one("SELECT canonical_name FROM commodities WHERE id=:cid", cid=cid) if cid else None
        loc_row = u.one("SELECT district,state FROM localities WHERE id=:lid", lid=lid) if lid else None
        locality = f'{loc_row["district"]}, {loc_row["state"]}' if loc_row and loc_row.get("district") else None
        return {
            "kind": "PRODUCE_DRAFT",
            "id": str(task.id),
            "revision": task.revision,
            "lifecycle_state": row["state"],
            "commodity_id": str(cid) if cid else None,
            "commodity": crop_row.get("canonical_name") if crop_row else None,
            "qty_kg": f.get("qty_kg"),
            "rate_paise_per_kg": f.get("ask_rate_paise_per_kg"),
            "budget_paise": None,
            "locality": locality,
            "ready_on": str(f["ready_on"]) if f.get("ready_on") else None,
            "available_until": str(f["available_until"])[:10] if f.get("available_until") else None,
            "pickup_mode": f.get("pickup_mode"),
            "divisible": f.get("divisible"),
            "missing_fields": _missing_task_fields(f, "PRODUCE_DRAFT"),
        }
    if task.kind == "GOAL":
        row = u.one(
            """SELECT g.status,g.commodity_id,c.canonical_name AS commodity,g.qty_kg,g.budget_mode,g.budget_paise,
                      g.needed_by,g.pickup_mode,g.grade_policy,g.allow_multiple,g.locality_scope
                 FROM buyer_goals g
            LEFT JOIN commodities c ON c.id=g.commodity_id
                WHERE g.id=:id AND g.buyer_id=:actor""",
            id=task.id,
            actor=p.user_id,
        )
        if not row:
            raise Fault("NOT_FOUND", 404)
        return {
            "kind": "GOAL",
            "id": str(task.id),
            "revision": task.revision,
            "lifecycle_state": row["status"],
            "commodity_id": str(row["commodity_id"]) if row.get("commodity_id") else None,
            "commodity": row.get("commodity"),
            "qty_kg": row.get("qty_kg"),
            "rate_paise_per_kg": None,
            "budget_mode": row.get("budget_mode"),
            "budget_paise": row.get("budget_paise"),
            "locality": None,
            "locality_scope": (row.get("locality_scope") or {}).get("mode") if isinstance(row.get("locality_scope"), dict) else None,
            "needed_by": str(row["needed_by"]) if row.get("needed_by") else None,
            "pickup_mode": row.get("pickup_mode"),
            "grade_policy": (row.get("grade_policy") or {}).get("mode") if isinstance(row.get("grade_policy"), dict) else None,
            "allow_multiple": row.get("allow_multiple"),
            "missing_fields": _missing_task_fields(row, "GOAL"),
        }
    row = u.one(
        """SELECT q.status,q.commodity_id,c.canonical_name AS commodity
             FROM quote_batches q
        LEFT JOIN commodities c ON c.id=q.commodity_id
            WHERE q.id=:id AND q.buyer_id=:actor""",
        id=task.id,
        actor=p.user_id,
    )
    if not row:
        raise Fault("NOT_FOUND", 404)
    return {
        "kind": "QUOTE_BATCH",
        "id": str(task.id),
        "revision": task.revision,
        "lifecycle_state": row["status"],
        "commodity_id": str(row["commodity_id"]) if row.get("commodity_id") else None,
        "commodity": row.get("commodity"),
        "qty_kg": None,
        "rate_paise_per_kg": None,
        "budget_paise": None,
        "locality": None,
        "missing_fields": [],
    }


def _commodity_id_by_name(u: Uow, name: str | None) -> str | None:
    if not name:
        return None
    row = u.one("SELECT id FROM commodities WHERE lower(canonical_name)=lower(:name) LIMIT 1", name=name)
    return str(row["id"]) if row else None


def recent_topic_context(u: Uow, p: Principal) -> dict[str, Any] | None:
    """Bounded semantic summary preserving the latest crop/intent across clarifications."""
    session(u, p)
    turns = u.all(
        """SELECT safe_result, context_ref FROM turns
            WHERE actor_id=:actor AND modality IN ('TEXT','AUDIO') AND status='COMPLETED'
              AND history_deleted_at IS NULL AND history_expires_at>clock_timestamp()
              AND safe_result->'result' IS NOT NULL
            ORDER BY created_at DESC, id DESC LIMIT 10""",
        actor=p.user_id,
    )
    first_question: str | None = None
    first_outcome: str | None = None
    for row in turns:
        res = (row.get("safe_result") or {}).get("result") or {}
        outcome = res.get("outcome")
        if outcome not in {"INFORMATION", "DRAFT", "RECOMMENDATION", "APPROVAL_REQUIRED", "CLARIFICATION"}:
            continue
        question = safe_visible(str(res.get("text") or ""))[:400] or None
        if first_question is None:
            first_question = question
            first_outcome = outcome
        cards = res.get("cards") or []
        if cards:
            card = cards[0]
            kind = card.get("kind")
            data = card.get("data") or {}
            if kind == "MARKET":
                crop = data.get("commodity")
                prices = data.get("prices") or []
                modal = prices[0].get("modal_paise_per_kg") if prices else None
                district = data.get("district")
                state = data.get("state")
                locality = f"{district}, {state}" if district and state else district
                return {
                    "outcome": first_outcome or outcome,
                    "intent": "market_reference",
                    "commodity_id": _commodity_id_by_name(u, crop),
                    "commodity": crop,
                    "locality_id": str(data["locality_id"]) if data.get("locality_id") else None,
                    "locality": safe_visible(locality)[:100] if locality else None,
                    "modal_paise_per_kg": modal if isinstance(modal, int) else None,
                    "observed_on": data.get("observed_on"),
                    "last_question": first_question,
                }
            if kind in {"PRODUCE_DRAFT", "GOAL"}:
                crop = data.get("commodity")
                fields = data.get("fields") if kind == "PRODUCE_DRAFT" else data
                cid = (fields or {}).get("commodity_id") or _commodity_id_by_name(u, crop)
                return {
                    "outcome": first_outcome or outcome,
                    "intent": kind.lower(),
                    "commodity_id": str(cid) if cid else None,
                    "commodity": crop,
                    "last_question": first_question,
                }
            if kind in {"SUPPLY", "DEMAND"}:
                items = data.get("items") or []
                crops_seen = {item.get("commodity") for item in items if item.get("commodity")}
                crop = next(iter(crops_seen)) if len(crops_seen) == 1 else None
                return {
                    "outcome": first_outcome or outcome,
                    "intent": "search_supply" if kind == "SUPPLY" else "discover_demand",
                    "commodity_id": _commodity_id_by_name(u, crop),
                    "commodity": crop,
                    "last_question": first_question,
                }
    if first_outcome is not None and (first_outcome != "CLARIFICATION" or first_question):
        return {"outcome": first_outcome, "intent": first_outcome.lower(), "last_question": first_question}
    return None


def recent_exchanges(u: Uow, p: Principal, limit: int = 12) -> list[dict[str, Any]]:
    """Bounded chronological window of the actor's recent spoken/typed exchanges."""
    session(u, p)
    rows = u.all(
        """SELECT locale,
                  COALESCE(corrected_text, original_text, safe_result#>>'{result,transcript}', provider_transcript) AS user_said,
                  COALESCE(response_text, safe_result#>>'{result,text}') AS assistant_said,
                  safe_result->'result' AS result_json
             FROM turns
            WHERE actor_id=:actor AND modality IN ('TEXT','AUDIO') AND status='COMPLETED'
              AND history_deleted_at IS NULL AND history_expires_at>clock_timestamp()
              AND safe_result->'result' IS NOT NULL
            ORDER BY created_at DESC, id DESC LIMIT :limit""",
        actor=p.user_id,
        limit=limit,
    )
    items: list[dict[str, Any]] = []
    for row in reversed(rows):
        res = row.get("result_json") or {}
        outcome = str(res.get("outcome") or "INFORMATION")
        crop = None
        cards = res.get("cards") or []
        if cards and isinstance(cards[0], dict):
            crop = (cards[0].get("data") or {}).get("commodity")
        u_txt = safe_visible(str(row.get("user_said") or ""))[:400] or None
        a_txt = safe_visible(str(row.get("assistant_said") or ""))[:400] or None
        if not u_txt and not a_txt:
            continue
        items.append({
            "locale": row.get("locale"),
            "outcome": outcome,
            "user_said": u_txt,
            "assistant_said": a_txt,
            "commodity": safe_visible(str(crop))[:80] if crop else None,
        })
    return items


def bounded_context(u: Uow, p: Principal, task: Task | None, *, include_topic: bool = True) -> Row:
    """Only actor-owned status and authoritative task context. Never expose counterparties."""
    session(u, p)
    profile = u.one("SELECT preferences FROM profiles WHERE user_id=:actor", actor=p.user_id)
    style = profile["preferences"].get("communication_style") if profile else None
    recent = []
    task_ctx = None
    if task is not None:
        task = owned(u, p, task)
        task_ctx = task_context_data(u, p, task)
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
    topic = recent_topic_context(u, p) if include_topic else None
    exchanges = recent_exchanges(u, p) if include_topic else []
    context: Row = {
        "recent_statuses": recent,
        "communication_style": safe_visible(style)[:100] if isinstance(style, str) else None,
        "task_context": task_ctx,
        "recent_topic": topic,
        "recent_exchanges": exchanges,
    }
    while exchanges and len(canonical(context).encode("utf-8")) > HISTORY_CONTEXT_BYTES:
        exchanges.pop(0)
    while recent and len(canonical(context).encode("utf-8")) > HISTORY_CONTEXT_BYTES:
        recent.pop()
    if topic and topic.get("last_question") and len(canonical(context).encode("utf-8")) > HISTORY_CONTEXT_BYTES:
        topic["last_question"] = None
    if len(canonical(context).encode("utf-8")) > HISTORY_CONTEXT_BYTES:
        context["recent_topic"] = None
    if len(canonical(context).encode("utf-8")) > HISTORY_CONTEXT_BYTES:
        context["communication_style"] = None
    return context


def _ensure_conversation(u: Uow, p: Principal) -> Row:
    u.run("INSERT INTO conversations(user_id) VALUES (:actor) ON CONFLICT(user_id) DO NOTHING", actor=p.user_id)
    row = u.one("SELECT * FROM conversations WHERE user_id=:actor", actor=p.user_id)
    if not row:
        raise Fault("CONVERSATION_UNAVAILABLE", 503)
    return row


def record_memory(
    u: Uow,
    p: Principal,
    *,
    channel: Literal["HTTP", "LIVE", "SYSTEM"],
    speaker: Literal["USER", "ASSISTANT"],
    content: str,
    locale: Locale | None = None,
    topic: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
) -> None:
    session(u, p)
    cleaned = safe_visible(content).strip()[:3900]
    if not cleaned:
        return
    conv = _ensure_conversation(u, p)
    expiry = u.now() + timedelta(days=history_days())
    topic_clean = safe_visible(topic).strip()[:120] if topic else None
    tools_json = canonical(tool_calls[:8]) if tool_calls else None
    u.run(
        """INSERT INTO conversation_memory
           (conversation_id, actor_id, channel, speaker, locale, content, topic, tool_calls, expires_at)
           VALUES (:cid, :actor, :channel, :speaker, :locale, :content, :topic, CAST(:tools AS jsonb), :expiry)""",
        cid=conv["id"],
        actor=p.user_id,
        channel=channel,
        speaker=speaker,
        locale=locale,
        content=cleaned,
        topic=topic_clean,
        tools=tools_json,
        expiry=expiry,
    )


def set_active_task(u: Uow, p: Principal, task: Task) -> dict[str, Any]:
    """Persist the actor's current active task onto conversations and bump generation (used by Gemini Live tools)."""
    session(u, p)
    verified = owned(u, p, task)
    conv = _ensure_conversation(u, p)
    u.run(
        """UPDATE conversations
              SET active_task_kind=:kind, active_task_id=:tid, generation=generation+1
            WHERE id=:cid""",
        kind=verified.kind,
        tid=verified.id,
        cid=conv["id"],
    )
    return tasks(u, p)


def update_memory_state(
    u: Uow,
    p: Principal,
    *,
    summary: str | None = None,
    patch: dict[str, Any] | None = None,
    remove_keys: list[str] | None = None,
) -> None:
    session(u, p)
    conv = _ensure_conversation(u, p)
    state: dict[str, Any] = dict(conv.get("memory_state") or {})
    if patch:
        for k, v in patch.items():
            key = safe_visible(str(k)).strip()[:64]
            if not key:
                continue
            if v is None:
                state.pop(key, None)
            elif isinstance(v, (bool, int, float)):
                state[key] = v
            elif isinstance(v, list):
                state[key] = [safe_visible(str(item))[:120] for item in v[:12]]
            else:
                state[key] = safe_visible(str(v)).strip()[:300]
    for key in remove_keys or ():
        state.pop(key, None)
    # Cap serialized memory_state under 2 KB
    while len(canonical(state).encode("utf-8")) > 2048 and state:
        oldest = next(iter(state))
        state.pop(oldest)
    new_summary = safe_visible(summary).strip()[:1900] if summary is not None else conv.get("memory_summary")
    u.run(
        """UPDATE conversations
              SET memory_summary=:summary,
                  memory_state=CAST(:state AS jsonb),
                  memory_updated_at=clock_timestamp()
            WHERE id=:cid""",
        summary=new_summary,
        state=canonical(state),
        cid=conv["id"],
    )


def load_agent_context(
    u: Uow,
    p: Principal,
    *,
    ui_context: Any = None,
    current_task: Task | None = None,
    limit: int = 18,
) -> dict[str, Any]:
    """Full owner-scoped memory + active commercial snapshot for the human agent."""
    session(u, p)
    profile = u.one(
        """SELECT p.display_name, p.language, p.locality_id, p.preferences,
                  l.office_name, l.district, l.state, l.pin
             FROM profiles p
             JOIN localities l ON l.id = p.locality_id
            WHERE p.user_id = :actor""",
        actor=p.user_id,
    )
    if not profile:
        raise Fault("PROFILE_REQUIRED", 403)
    conv = u.one("SELECT * FROM conversations WHERE user_id=:actor", actor=p.user_id)
    resolved_task = current_task or (active_task(u, p, conv) if conv else None)
    task_ctx = task_context_data(u, p, resolved_task) if resolved_task else None

    owned_drafts: list[dict[str, Any]] = []
    owned_listings: list[dict[str, Any]] = []
    owned_goals: list[dict[str, Any]] = []
    owned_quotes: list[dict[str, Any]] = []
    if p.role == "SELLER":
        for drow in u.all(
            """SELECT id, version, fields FROM produce_drafts
                WHERE seller_id=:actor AND state='DRAFT'
                ORDER BY id DESC LIMIT 8""",
            actor=p.user_id,
        ):
            f = drow.get("fields") or {}
            cname = None
            if f.get("commodity_id"):
                cr = u.one("SELECT canonical_name FROM commodities WHERE id=:cid", cid=f["commodity_id"])
                cname = cr["canonical_name"] if cr else None
            owned_drafts.append(
                {
                    "id": str(drow["id"]),
                    "revision": drow["version"],
                    "commodity": cname,
                    "qty_kg": f.get("qty_kg"),
                    "rate_rupees_per_kg": (f["ask_rate_paise_per_kg"] / 100) if f.get("ask_rate_paise_per_kg") else None,
                    "ready_on": str(f["ready_on"]) if f.get("ready_on") else None,
                    "available_until": str(f["available_until"])[:10] if f.get("available_until") else None,
                    "pickup_mode": f.get("pickup_mode"),
                    "divisible": f.get("divisible"),
                    "missing_fields": _missing_task_fields(f, "PRODUCE_DRAFT"),
                }
            )
        for lrow in u.all(
            """SELECT l.id, l.version, l.status, c.canonical_name AS commodity, l.remaining_qty_kg,
                      l.ask_rate_paise_per_kg, l.ready_on, l.available_until, l.pickup_mode, l.divisible
                 FROM listings l JOIN commodities c ON c.id=l.commodity_id
                WHERE l.seller_id=:actor AND l.status='PUBLISHED' AND l.available_until>clock_timestamp()
                ORDER BY l.confirmed_at DESC, l.id DESC LIMIT 8""",
            actor=p.user_id,
        ):
            owned_listings.append(
                {
                    "id": str(lrow["id"]),
                    "version": lrow["version"],
                    "commodity": lrow["commodity"],
                    "remaining_qty_kg": lrow["remaining_qty_kg"],
                    "rate_rupees_per_kg": lrow["ask_rate_paise_per_kg"] / 100,
                    "ready_on": str(lrow["ready_on"]),
                    "available_until": str(lrow["available_until"])[:10],
                    "pickup_mode": lrow["pickup_mode"],
                    "divisible": lrow["divisible"],
                }
            )
    else:
        for grow in u.all(
            """SELECT g.id, g.revision, g.status, c.canonical_name AS commodity, g.qty_kg,
                      g.budget_mode, g.budget_paise, g.needed_by, g.pickup_mode,
                      g.locality_scope, g.grade_policy, g.allow_multiple, g.supplier_mode
                 FROM buyer_goals g LEFT JOIN commodities c ON c.id=g.commodity_id
                WHERE g.buyer_id=:actor AND g.status<>'CLOSED'
                ORDER BY g.id DESC LIMIT 8""",
            actor=p.user_id,
        ):
            owned_goals.append(
                {
                    "id": str(grow["id"]),
                    "revision": grow["revision"],
                    "status": grow["status"],
                    "commodity": grow.get("commodity"),
                    "qty_kg": grow.get("qty_kg"),
                    "budget_mode": grow.get("budget_mode"),
                    "budget_rupees": (grow["budget_paise"] / 100) if grow.get("budget_paise") is not None else None,
                    "needed_by": str(grow["needed_by"]) if grow.get("needed_by") else None,
                    "pickup_mode": grow.get("pickup_mode"),
                    "supplier_mode": grow.get("supplier_mode"),
                    "missing_fields": _missing_task_fields(grow, "GOAL"),
                }
            )
        for qrow in u.all(
            """SELECT q.id, q.version, q.status, c.canonical_name AS commodity
                 FROM quote_batches q LEFT JOIN commodities c ON c.id=q.commodity_id
                WHERE q.buyer_id=:actor AND q.status<>'DISCARDED'
                ORDER BY q.id DESC LIMIT 5""",
            actor=p.user_id,
        ):
            owned_quotes.append(
                {
                    "id": str(qrow["id"]),
                    "version": qrow["version"],
                    "status": qrow["status"],
                    "commodity": qrow.get("commodity"),
                }
            )

    open_offers: list[dict[str, Any]] = []
    for orow in u.all(
        """SELECT o.id, o.version, o.state, c.canonical_name AS commodity,
                  t.qty_kg, t.rate_paise_per_kg, t.collection_terms,
                  sp.display_name AS seller_name, bp.display_name AS buyer_name
             FROM offers o
             JOIN offer_terms t ON t.offer_id=o.id AND t.terms_version=o.current_terms_version
             JOIN listings l ON l.id=o.listing_id
             JOIN commodities c ON c.id=l.commodity_id
             JOIN profiles sp ON sp.user_id=o.seller_id
             JOIN profiles bp ON bp.user_id=o.buyer_id
            WHERE (o.buyer_id=:actor OR o.seller_id=:actor) AND o.state='OPEN'
            ORDER BY o.id DESC LIMIT 8""",
        actor=p.user_id,
    ):
        open_offers.append(
            {
                "id": str(orow["id"]),
                "version": orow["version"],
                "state": orow["state"],
                "commodity": orow["commodity"],
                "qty_kg": orow["qty_kg"],
                "rate_rupees_per_kg": orow["rate_paise_per_kg"] / 100,
                "pickup": (orow.get("collection_terms") or {}).get("pickup") if isinstance(orow.get("collection_terms"), dict) else None,
                "counterparty": orow["buyer_name"] if p.role == "SELLER" else orow["seller_name"],
            }
        )

    mem_rows = u.all(
        """SELECT channel, speaker, locale, content, topic, tool_calls, created_at
             FROM conversation_memory
            WHERE actor_id=:actor AND expires_at>clock_timestamp()
            ORDER BY created_at DESC, id DESC LIMIT :limit""",
        actor=p.user_id,
        limit=limit,
    )
    mem_history = [
        {
            "channel": m["channel"],
            "speaker": m["speaker"],
            "locale": m["locale"],
            "content": safe_visible(m["content"])[:800],
            "topic": m.get("topic"),
            "tools": m.get("tool_calls"),
        }
        for m in reversed(mem_rows)
    ]
    if not mem_history:
        for ex in recent_exchanges(u, p, limit=10):
            if ex.get("user_said"):
                mem_history.append({"channel": "HTTP", "speaker": "USER", "locale": ex.get("locale"), "content": ex["user_said"], "topic": ex.get("commodity")})
            if ex.get("assistant_said"):
                mem_history.append({"channel": "HTTP", "speaker": "ASSISTANT", "locale": ex.get("locale"), "content": ex["assistant_said"], "topic": ex.get("commodity")})

    selected_ctx = None
    if ui_context is not None:
        selected_ctx = {"kind": ui_context.kind, "id": str(ui_context.id), "version": ui_context.version}

    return {
        "profile": {
            "display_name": profile["display_name"],
            "role": p.role,
            "language": profile["language"],
            "locality": f"{profile['office_name']}, {profile['district']}, {profile['state']}",
            "district": profile["district"],
            "state": profile["state"],
            "preferences": dict(profile.get("preferences") or {}),
        },
        "active_task": task_ctx,
        "owned_drafts": owned_drafts,
        "owned_listings": owned_listings,
        "owned_goals": owned_goals,
        "owned_quotes": owned_quotes,
        "open_offers": open_offers,
        "ui_context": selected_ctx,
        "memory_summary": conv.get("memory_summary") if conv else None,
        "memory_state": dict(conv.get("memory_state") or {}) if conv else {},
        "recent_memory": mem_history,
        "recent_topic": recent_topic_context(u, p),
    }


def live_context_brief(u: Uow, p: Principal, task: Task | dict[str, Any] | None) -> str:
    """Rich actor-owned context summary + persistent PG memory to seed Gemini Live at connect/reconnect."""
    t_obj = Task.model_validate(task) if isinstance(task, dict) else task
    ctx = load_agent_context(u, p, current_task=t_obj, limit=12)
    prof = ctx["profile"]
    parts: list[str] = [
        f"USER PROFILE: name={prof['display_name']}, role={prof['role']}, language={prof['language']}, locality={prof['locality']}, prefs={canonical(prof['preferences'])}"
    ]
    if ctx.get("memory_summary"):
        parts.append(f"CONVERSATION SUMMARY: {ctx['memory_summary']}")
    if ctx.get("memory_state"):
        parts.append(f"REMEMBERED FACTS & PREFERENCES: {canonical(ctx['memory_state'])}")
    if ctx.get("active_task"):
        parts.append(f"ACTIVE TASK: {canonical(ctx['active_task'])}")
    if ctx.get("owned_drafts"):
        parts.append(f"SELLER DRAFTS: {canonical(ctx['owned_drafts'][:4])}")
    if ctx.get("owned_listings"):
        parts.append(f"PUBLISHED LISTINGS: {canonical(ctx['owned_listings'][:4])}")
    if ctx.get("owned_goals"):
        parts.append(f"BUYER GOALS: {canonical(ctx['owned_goals'][:4])}")
    if ctx.get("open_offers"):
        parts.append(f"OPEN OFFERS: {canonical(ctx['open_offers'][:4])}")
    mem = ctx.get("recent_memory") or []
    if mem:
        lines = [f"- {m['speaker']} ({m.get('locale') or 'en'}): {m['content'][:280]}" for m in mem[-10:]]
        parts.append("RECENT MEMORY:\n" + "\n".join(lines))
    return "\n".join(parts)[:3600]
