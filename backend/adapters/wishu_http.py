"""Versioned Wishu inbound adapters. No transaction spans interpretation or speech."""

from __future__ import annotations

import asyncio
import json
from time import monotonic
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from adapters import wishu_history
from adapters import wishu_store as store
from adapters.access import Sql, database, engine, principal
from adapters.farmer_http import market_data
from adapters.google_gemini import configure_gemini
from adapters.google_speech import configure_voice
from intelligence.contracts import (
    REGISTRY,
    AgentTurnResult,
    Answer,
    AudioInput,
    CanonicalSpeech,
    Clarify,
    ModelInterpretation,
    ModelRequest,
    ProviderError,
    Target,
    Task,
    TurnRequest,
)
from intelligence.dialogue import clarification, crops, tr, words
from commerce import procurement, quotes, supply
from intelligence.gateway import Gateway
from intelligence.history import history_days, safe_visible
from intelligence.numbers import mentions, normalize, validate_interpretation
from intelligence.tools import execute, market_question, market_result
from market import reference
from shared.core import Fault, Principal, Uow, require

router = APIRouter(tags=["Wishu"])
gateway = Gateway()
configure_voice(gateway)
configure_gemini(gateway)
MAX_BYTES = 5 * 1024 * 1024


@router.get("/capabilities")
def capabilities(p: Principal = Depends(principal)) -> dict[str, Any]:
    require(p.role in REGISTRY, "WISHU_ROLE", 403)
    return {
        "tools": sorted(REGISTRY[p.role]),
        "llm": bool(gateway.models),
        "stt": bool(gateway.listeners),
        "tts": bool(gateway.speaker),
        "locales": ["en", "hi", "te"],
        "recognition_locales": sorted(
            {tag for listener in gateway.listeners for tag in getattr(listener, "locales", ())}
        ),
        "speech_locales": sorted(getattr(gateway.speaker, "voices", {})),
        "history_retention_days": history_days(),
        "mode": "ASSISTED" if gateway.models else "STRUCTURED",
    }


@router.get("/wishu/tasks")
def tasks(
    cursor: UUID | None = None, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> dict[str, Any]:
    page = store.tasks(u, p, cursor)
    task = page["active_task"]
    if task:
        if task.kind == "GOAL":
            data = procurement.get_goal(u, p, task.id)
        elif task.kind == "QUOTE_BATCH":
            data = quotes.get(u, p, task.id)
        else:
            data = supply.draft_view(u, p, task.id)
        page["active_card"] = {"kind": task.kind, "data": data}
    return page


@router.post("/wishu/tasks/{id}/resume")
def resume(
    id: UUID, task: Task, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> dict[str, Any]:
    require(task.id == id, "NOT_FOUND", 404)
    return store.resume(u, p, task)


@router.get("/wishu/turns/{id}")
def get_turn(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")) -> AgentTurnResult:
    return store.status(u, p, id)


@router.post("/wishu/turns/{id}/cancel")
def cancel(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")) -> AgentTurnResult:
    return store.status(u, p, id, True)


def _claim(p: Principal, r: TurnRequest, audio: AudioInput | None) -> store.Claim | AgentTurnResult:
    with engine.begin() as conn:
        return store.claim(Sql(conn), p, r, audio)


def _finish(
    p: Principal,
    t: store.Claim,
    answer: Answer | None,
    interpretation: ModelInterpretation | None,
    deadline: float,
    provider_transcript: str | None,
) -> AgentTurnResult:
    for attempt in range(3):
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                u = Sql(conn)
                prior = store.generation_check(u, p, t)
                if prior:
                    return prior
                if answer is None:
                    try:
                        with u.savepoint():
                            if t.task:
                                require(store.owned(u, p, t.task) == t.task, "STALE_TASK", 409)
                            profile = u.one(
                                """SELECT p.language,p.locality_id,l.district,l.state,l.office_name
                                  FROM profiles p JOIN localities l ON l.id=p.locality_id WHERE p.user_id=:actor""",
                                actor=p.user_id,
                            )
                            if not profile:
                                raise Fault("SESSION_EXPIRED", 401)
                            result = execute(u, p, t.request, t.task, t.locale, profile, interpretation)
                    except Clarify as exc:
                        result = clarification(t.locale, str(exc))
                    except ValidationError:
                        result = clarification(t.locale, "ambiguous")
                    except Fault as exc:
                        if exc.status == 401:
                            raise
                        result = Answer(
                            outcome="CLARIFICATION",
                            text=tr(t.locale, "target" if exc.status in (403, 404, 409) else "ambiguous"),
                            error_code=exc.code,
                        )
                else:
                    result = answer
                if monotonic() > deadline and result.outcome != "FAILED":
                    raise Fault("EXPIRED_TURN", 409)
                return store.save(u, p, t, result, bool(gateway.speaker), provider_transcript)
        except DBAPIError as exc:
            if attempt == 2 or getattr(exc.orig, "sqlstate", None) not in {"40001", "40P01"}:
                raise
    raise Fault("TURN_UNAVAILABLE", 503)


def _bounded_context(p: Principal, task: Task | None) -> dict[str, Any]:
    with engine.begin() as conn:
        return store.bounded_context(Sql(conn), p, task)


def _market_selection(p: Principal, text: str) -> tuple[UUID, UUID]:
    with engine.begin() as conn:
        u = Sql(conn)
        store.session(u, p)
        ids = crops(text, reference.aliases(u))
        if len(ids) != 1:
            raise Clarify("commodity")
        profile = u.one("SELECT locality_id FROM profiles WHERE user_id=:actor", actor=p.user_id)
        if not profile:
            raise Fault("PROFILE_REQUIRED", 403)
        return ids[0], profile["locality_id"]


async def process(p: Principal, r: TurnRequest, audio: AudioInput | None = None) -> AgentTurnResult:
    deadline = monotonic() + gateway.turn_seconds
    claim = await run_in_threadpool(_claim, p, r, audio)
    if isinstance(claim, AgentTurnResult):
        return claim
    answer = None
    interpretation = None
    provider_transcript = None
    try:
        if audio:
            recognized = await gateway.call(
                gateway.listeners,
                lambda provider: provider.transcribe(audio, claim.locale, deadline),
                deadline,
            )
            provider_transcript = recognized.raw_text or recognized.text
            answer = Answer(
                outcome="INFORMATION",
                text=tr(claim.locale, "request"),
                transcript=safe_visible(recognized.text),
                transcript_mode=recognized.mode,
                transcript_provider=recognized.provider,
            )
        elif gateway.models:
            new_task = words(normalize(r.text or ""), "new|new draft|नया|కొత్త")
            relevant_task = None if new_task or r.ui_context else claim.task
            selected = r.ui_context or relevant_task
            target = Target(kind=selected.kind, id=selected.id) if selected else Target(kind="NONE")
            model_req = ModelRequest(
                role="BUYER" if p.role == "BUYER" else "SELLER",
                locale=claim.locale,
                allowed_tools=sorted(REGISTRY[p.role]),
                transcript=r.text or "",
                target=target,
                **await run_in_threadpool(_bounded_context, p, relevant_task),
            )
            until = min(deadline, monotonic() + gateway.model_seconds)
            interpretation = await gateway.call(
                gateway.models, lambda model: model.interpret(model_req, until), until
            )
            # Read-only comparisons parse each scenario independently inside execute.
            comparing = interpretation.requested_tool in {"compare_offer","compare_expenses"}
            validate_interpretation(model_req, interpretation, [] if comparing else mentions(r.text or ""))
    except Clarify as exc:
        answer = clarification(claim.locale, str(exc))
    except ProviderError as exc:
        if r.modality != "TEXT" or exc.code not in ("UNAVAILABLE", "TIMEOUT", "RATE_LIMIT"):
            answer = Answer(outcome="FAILED", text=tr(claim.locale, "unavailable"), error_code=exc.code)
    text = normalize(r.text or "").casefold().strip()
    tool = interpretation.requested_tool if interpretation else None
    if answer is None and not r.ui_context and (tool == "market_reference" or (tool is None and market_question(text))):
        try:
            async with asyncio.timeout_at(asyncio.get_running_loop().time() + max(0, deadline - monotonic())):
                selection = await run_in_threadpool(_market_selection, p, text)
                answer = market_result(await market_data(*selection), claim.locale)
        except Clarify as exc:
            answer = clarification(claim.locale, str(exc))
        except TimeoutError:
            answer = Answer(outcome="FAILED", text=tr(claim.locale, "unavailable"), error_code="TIMEOUT")
    return await run_in_threadpool(_finish, p, claim, answer, interpretation, deadline, provider_transcript)


async def _parse(request: Request) -> tuple[TurnRequest, AudioInput | None]:
    try:
        if request.headers.get("content-type", "").startswith("multipart/form-data"):
            async with request.form(max_files=1, max_fields=8, max_part_size=16384) as form:
                fields = dict(form)
                part = fields.pop("audio", None)
                if not isinstance(part, UploadFile):
                    raise Fault("AUDIO_REQUIRED")
                data = await part.read(MAX_BYTES + 1)
                require(0 < len(data) <= MAX_BYTES, "AUDIO_SIZE", 413)
                mime = (part.content_type or "").split(";")[0].lower()
                require(
                    mime in {"audio/webm", "audio/ogg", "audio/wav", "audio/mp4", "audio/mpeg"},
                    "INVALID_AUDIO",
                )
                for key in ("task_ref", "ui_context", "expected_generation"):
                    if key in fields:
                        value = fields[key]
                        if not isinstance(value, str):
                            raise Fault("INVALID_TURN")
                        fields[key] = json.loads(value)
                return TurnRequest.model_validate(fields), AudioInput(data=data, mime=mime)
        body = await request.body()
        require(len(body) <= 32768, "INVALID_TURN", 413)
        return TurnRequest.model_validate_json(body), None
    except (ValidationError, json.JSONDecodeError) as exc:
        raise Fault("INVALID_TURN") from exc


@router.post(
    "/wishu/turn",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": TurnRequest.model_json_schema()},
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "audio": {"type": "string", "format": "binary"},
                            "client_turn_id": {"type": "string", "format": "uuid"},
                            "modality": {"type": "string", "enum": ["AUDIO"]},
                        },
                    }
                },
            },
        }
    },
)
async def turn(request: Request, p: Principal = Depends(principal)) -> AgentTurnResult:
    r, audio = await _parse(request)
    return await process(p, r, audio)


def _speech_source(p: Principal, id: UUID) -> tuple[CanonicalSpeech, Any]:
    with engine.begin() as conn:
        u = Sql(conn)
        saved = store.status(u, p, id)
        require(saved.speech_status == "AVAILABLE" and not saved.transcript, "SPEECH_UNAVAILABLE", 503)
        info = store.lookup(u, p, id)["safe_result"]
        return CanonicalSpeech(text=saved.text), info["locale"]


@router.post("/wishu/turns/{id}/speech")
async def speech(id: UUID, p: Principal = Depends(principal)) -> Response:
    text, locale = await run_in_threadpool(_speech_source, p, id)
    if not gateway.speaker:
        raise Fault("SPEECH_UNAVAILABLE", 503)
    try:
        from intelligence.telemetry import measure
        with measure(gateway.speaker):
            audio = await asyncio.wait_for(gateway.speaker.synthesize(text, locale, monotonic() + 10), 10)
    except (TimeoutError, ProviderError) as exc:
        raise Fault("SPEECH_UNAVAILABLE", 503) from exc
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@router.get("/wishu/history")
def history(
    q: str = Query("", max_length=200),
    cursor: UUID | None = None,
    limit: int = Query(30, ge=1, le=100),
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> dict[str, Any]:
    return wishu_history.list_history(u, p, query=q, cursor=cursor, limit=limit)


@router.post("/wishu/history/{id}/resume")
def resume_history(id: UUID, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")):
    return wishu_history.resume_history(u, p, id)


@router.delete("/wishu/history/{id}", status_code=204)
def clear_history(
    id: UUID,
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> Response:
    wishu_history.clear_history(u, p, id)
    return Response(status_code=204)
