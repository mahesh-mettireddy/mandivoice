"""Versioned Wishu inbound adapters. No transaction spans interpretation or speech."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from adapters import wishu_history
from adapters import wishu_store as store
from adapters.access import Sql, database, engine, principal
from adapters.ai_provider import (
    ProviderStatus,
    allow_paid_providers,
    check_ai_rate_limit,
    configure_ai_providers,
    market_live_enabled,
    resolved_provider,
    voice_session_max_minutes,
)
from adapters.farmer_http import market_data
from adapters.google_agent import GoogleAgent
from adapters.google_gemini import GoogleGemini
from adapters.google_speech import LOCALES, configure_voice
from commerce import procurement, quotes, supply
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
    TranscriptResult,
    TurnRequest,
)
from intelligence.dialogue import (
    NEW_TASK_PATTERN,
    clarification,
    crops,
    parse_dates,
    spoken_summary,
    tr,
    words,
)
from intelligence.gateway import Gateway
from intelligence.history import history_days, safe_visible
from intelligence.numbers import grounded_mentions, normalize, validate_interpretation
from intelligence.tools import check_dispatch, draft_rate_reply, execute, market_question, market_result
from market import reference
from shared.core import Fault, Principal, Uow, require

router = APIRouter(tags=["Wishu"])
gateway = Gateway()
if resolved_provider() == "vertex" and allow_paid_providers():
    configure_voice(gateway)
provider_status: ProviderStatus = configure_ai_providers(gateway)
MAX_BYTES = 5 * 1024 * 1024


def _agent_ready() -> bool:
    if gateway.agent is None:
        return False
    if not isinstance(gateway.agent, GoogleAgent):
        return True
    if gateway.agent.api_mode == "developer_api":
        return True
    # Preserve tests that monkeypatch gateway.models to () or a mock LanguageModelPort.
    return len(gateway.models) == 1 and isinstance(gateway.models[0], GoogleGemini)


@router.get("/capabilities")
def capabilities(p: Principal = Depends(principal)) -> dict[str, Any]:
    from adapters.wishu_live import enabled
    require(p.role in REGISTRY, "WISHU_ROLE", 403)
    return {
        "native_live": enabled(),
        "tools": sorted(REGISTRY[p.role]),
        "llm": bool(gateway.models or gateway.agent),
        "stt": bool(gateway.listeners),
        "tts": bool(gateway.speaker),
        "locales": ["en", "hi", "te"],
        "recognition_locales": sorted(
            {tag for listener in gateway.listeners for tag in getattr(listener, "locales", ())}
        ),
        "speech_locales": sorted(getattr(gateway.speaker, "voices", {})),
        "history_retention_days": history_days(),
        "mode": "ASSISTED" if (gateway.models or gateway.agent) else "STRUCTURED",
        "ai_provider": provider_status.provider,
        "ai_mode": provider_status.mode,
        "ai_status": provider_status.status,
        "simulated": provider_status.simulated,
        "ai_notice": provider_status.notice,
        "text_model": provider_status.text_model,
        "live_model": provider_status.live_model if enabled() else None,
        "voice_session_max_minutes": voice_session_max_minutes(),
        "market_live": market_live_enabled(),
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
    spoken: TranscriptResult | None = None,
) -> AgentTurnResult:
    for attempt in range(3):
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                u = Sql(conn)
                prior = store.generation_check(u, p, t)
                if prior:
                    return prior
                if monotonic() >= deadline:
                    raise Fault("EXPIRED_TURN", 409)
                if answer is None:
                    try:
                        with u.savepoint():
                            if t.task:
                                require(store.owned(u, p, t.task) == t.task, "STALE_TASK", 409)
                            profile = u.one(
                                """SELECT p.language,p.locality_id,p.preferences,l.district,l.state,l.office_name
                                  FROM profiles p JOIN localities l ON l.id=p.locality_id WHERE p.user_id=:actor""",
                                actor=p.user_id,
                            )
                            if not profile:
                                raise Fault("SESSION_EXPIRED", 401)
                            if monotonic() >= deadline:
                                raise Fault("EXPIRED_TURN", 409)
                            result = execute(u, p, t.request, t.task, t.locale, profile, interpretation)
                    except Clarify as exc:
                        result = clarification(t.locale, str(exc))
                    except ValidationError:
                        result = clarification(t.locale, "ambiguous")
                    except Fault as exc:
                        if exc.status == 401 or exc.code == "EXPIRED_TURN":
                            raise
                        result = Answer(
                            outcome="CLARIFICATION",
                            text=tr(t.locale, "target" if exc.status in (403, 404, 409) else "ambiguous"),
                            error_code=exc.code,
                        )
                else:
                    result = answer
                if monotonic() >= deadline:
                    raise Fault("EXPIRED_TURN", 409)
                if spoken:
                    result = result.model_copy(
                        update={
                            "transcript": safe_visible(spoken.text),
                            "transcript_mode": spoken.mode,
                            "transcript_provider": spoken.provider,
                        }
                    )
                speaker = gateway.speaker
                available = speaker is not None and t.locale in getattr(speaker, "voices", LOCALES)
                saved = store.save(u, p, t, result, available, provider_transcript)
                if monotonic() >= deadline:
                    raise Fault("EXPIRED_TURN", 409)
                return saved
        except Fault as exc:
            if exc.code != "EXPIRED_TURN":
                raise
            # The domain transaction has rolled back. Never retry its executor.
            with engine.begin() as conn:
                u = Sql(conn)
                prior = store.generation_check(u, p, t)
                if prior:
                    return prior
                failed = Answer(outcome="FAILED", text=tr(t.locale, "unavailable"), error_code="EXPIRED_TURN")
                return store.save(u, p, t, failed, False, provider_transcript)
        except DBAPIError as exc:
            if attempt == 2 or getattr(exc.orig, "sqlstate", None) not in {"40001", "40P01"}:
                raise
    raise Fault("TURN_UNAVAILABLE", 503)


def _bounded_context(p: Principal, task: Task | None, include_topic: bool = True) -> dict[str, Any]:
    with engine.begin() as conn:
        return store.bounded_context(Sql(conn), p, task, include_topic=include_topic)


def _market_selection(
    p: Principal, text: str, *, active_task: Task | None = None, new_task: bool = False
) -> tuple[UUID, UUID]:
    with engine.begin() as conn:
        u = Sql(conn)
        store.session(u, p)
        profile = u.one("SELECT locality_id FROM profiles WHERE user_id=:actor", actor=p.user_id)
        if not profile:
            raise Fault("PROFILE_REQUIRED", 403)
        ids = crops(text, reference.aliases(u))
        if len(ids) > 1:
            raise Clarify("commodity")
        if len(ids) == 1:
            return ids[0], profile["locality_id"]
        if new_task:
            raise Clarify("commodity_missing")
        topic = store.recent_topic_context(u, p)
        if topic and topic.get("intent") in {"market_reference", "search_supply"} and topic.get("commodity_id"):
            return UUID(str(topic["commodity_id"])), profile["locality_id"]
        if active_task is not None:
            tc = store.task_context_data(u, p, active_task)
            if tc.get("commodity_id"):
                return UUID(str(tc["commodity_id"])), profile["locality_id"]
        if topic and topic.get("commodity_id"):
            return UUID(str(topic["commodity_id"])), profile["locality_id"]
        raise Clarify("commodity_missing")


def _is_market_followup(p: Principal, text: str, ui_context: Any, new_task: bool) -> bool:
    if ui_context or new_task or re.search(r"\d", text):
        return False
    if words(text, "sell|buy|purchase|draft|publish|offer|counter|reject|close|approve|exclude|worth|value|how much|बेचना|खरीदना|అమ్మాలి|కొనాలి"):
        return False
    if not words(text, "district|locality|area|mandi|here|about|what about|same|that|it|this crop|जिला|इलाका|यहाँ|इसका|జిల్లా|ప్రాంతం|ఇక్కడ|దీని"):
        return False
    with engine.begin() as conn:
        u = Sql(conn)
        topic = store.recent_topic_context(u, p)
        return bool(topic and topic.get("intent") == "market_reference" and topic.get("commodity_id"))


async def process(p: Principal, r: TurnRequest, audio: AudioInput | None = None) -> AgentTurnResult:
    deadline = monotonic() + gateway.turn_seconds
    claim = await run_in_threadpool(_claim, p, r, audio)
    if isinstance(claim, AgentTurnResult):
        return claim
    answer = None
    interpretation = None
    provider_transcript = None
    recognized = None
    try:
        if audio:
            locale = claim.locale
            recognized = await gateway.call(
                gateway.listeners,
                lambda provider: provider.transcribe(audio, locale, deadline),
                deadline,
            )
            provider_transcript = recognized.raw_text or recognized.text
            if (recognized.mode != "RECOGNIZED" or recognized.locale != LOCALES[claim.locale]
                    or safe_visible(recognized.text) != recognized.text
                    or not recognized.text.strip()):
                raise Clarify("ambiguous")
            if recognized.confidence is None or recognized.confidence < 0.90:
                if r.correction_of:
                    raise Clarify("retry_limit")
                reason = "unscored" if recognized.confidence is None else "request"
                if any(c.isdigit() for c in recognized.text):
                    reason = "repeat_terms"
                    if (claim.task and claim.task.kind == "PRODUCE_DRAFT" and not r.ui_context
                            and words(normalize(recognized.text), "rupees|rupee|रुपये|రూపాయలు")):
                        reason = "repeat_rate"
                answer = Answer(outcome="CLARIFICATION", text=tr(locale, reason),
                                error_code="UNSCORED" if recognized.confidence is None else "REQUEST")
                return await run_in_threadpool(_finish, p, claim, answer, None, deadline, provider_transcript, recognized)
            # Keep the original claim hash and AUDIO history. Only the executor
            # receives a validated text view of the recognized utterance.
            r = TurnRequest.model_validate({**r.model_dump(), "modality":"TEXT", "text":recognized.text})
            claim = replace(claim, request=r)
            if monotonic() >= deadline:
                raise ProviderError("TIMEOUT")
        normalized_input = normalize(r.text or "")
        new_task = words(normalized_input, NEW_TASK_PATTERN)
        quote_switch = (
            claim.task is not None
            and claim.task.kind != "QUOTE_BATCH"
            and words(normalized_input, "private quote|निजी भाव|వ్యక్తిగత ధర")
            and not words(normalized_input, r"\badd\b|जोड़ें|చేర్చు")
        )
        relevant_task = None if new_task or quote_switch or r.ui_context else claim.task
        if _agent_ready() and gateway.agent is not None:
            if not check_ai_rate_limit(p.user_id):
                raise ProviderError("RATE_LIMIT")
            until = min(deadline, monotonic() + max(gateway.model_seconds, 15.0))
            answer = await gateway.agent.respond(
                p,
                claim.locale,
                r.text or "",
                channel="HTTP",
                ui_context=r.ui_context,
                current_task=relevant_task,
                deadline=until,
            )
        elif gateway.models:
            selected = r.ui_context or relevant_task
            target = Target(kind=selected.kind, id=selected.id) if selected else Target(kind="NONE")
            model_req = ModelRequest(
                role="BUYER" if p.role == "BUYER" else "SELLER",
                locale=claim.locale,
                allowed_tools=sorted(REGISTRY[p.role]),
                transcript=r.text or "",
                target=target,
                **await run_in_threadpool(_bounded_context, p, relevant_task, not new_task and not quote_switch and not r.ui_context),
            )
            until = min(deadline, monotonic() + gateway.model_seconds)
            interpretation = await gateway.call(
                gateway.models, lambda model: model.interpret(model_req, until), until
            )
            from datetime import datetime

            from market.reference import INDIA
            reply_text = draft_rate_reply(r.text or "", relevant_task)
            cleaned_text = (
                parse_dates(reply_text, datetime.now(INDIA).date())[0]
                if interpretation.intent in {"CREATE_DRAFT", "PATCH_DRAFT", "PREPARE_REVIEW", "PREVIEW"}
                else reply_text
            )
            validate_interpretation(model_req, interpretation, grounded_mentions(cleaned_text, interpretation))
    except Clarify as exc:
        answer = clarification(claim.locale, str(exc))
    except ProviderError as exc:
        if exc.code in {"INVALID_KEY", "QUOTA_EXHAUSTED", "MODEL_UNAVAILABLE"}:
            answer = Answer(outcome="FAILED", text=tr(claim.locale, exc.code.lower()), error_code=exc.code)
        elif exc.code == "RATE_LIMIT" and _agent_ready():
            answer = Answer(outcome="FAILED", text=tr(claim.locale, "rate_limit"), error_code=exc.code)
        elif audio or exc.code not in ("UNAVAILABLE", "TIMEOUT", "RATE_LIMIT"):
            answer = Answer(outcome="FAILED", text=tr(claim.locale, "unavailable"), error_code=exc.code)
    text = normalize(r.text or "").casefold().strip()
    tool = interpretation.requested_tool if interpretation else None
    if answer is None and interpretation:
        try:
            check_dispatch(text, p, claim.task, r, interpretation)
        except Clarify as exc:
            answer = clarification(claim.locale, str(exc))
    if answer is None and not r.ui_context and (
        tool == "market_reference"
        or (tool is None and (market_question(text) or await run_in_threadpool(_is_market_followup, p, text, r.ui_context, new_task)))
    ):
        try:
            async with asyncio.timeout_at(asyncio.get_running_loop().time() + max(0, deadline - monotonic())):
                selection = await run_in_threadpool(
                    lambda: _market_selection(p, text, active_task=relevant_task, new_task=new_task)
                )
                answer = market_result(await market_data(*selection), claim.locale)
        except Clarify as exc:
            answer = clarification(claim.locale, str(exc))
        except TimeoutError:
            answer = Answer(outcome="FAILED", text=tr(claim.locale, "unavailable"), error_code="TIMEOUT")
    return await run_in_threadpool(_finish, p, claim, answer, interpretation, deadline, provider_transcript, recognized)


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    require(len(fields) == len(pairs), "INVALID_TURN")
    return fields


async def _parse(request: Request) -> tuple[TurnRequest, AudioInput | None]:
    try:
        multipart = request.headers.get("content-type", "").lower().startswith("multipart/form-data")
        limit = MAX_BYTES + 9 * 16384 if multipart else 32768
        lengths = request.headers.getlist("content-length")
        if lengths:
            require(len(lengths) == 1 and lengths[0].isascii() and lengths[0].isdigit(), "INVALID_TURN")
            require(int(lengths[0]) <= limit, "AUDIO_SIZE" if multipart else "INVALID_TURN", 413)
        body = bytearray()
        async for chunk in request.stream():
            require(len(body) + len(chunk) <= limit, "AUDIO_SIZE" if multipart else "INVALID_TURN", 413)
            body.extend(chunk)
        if multipart:
            async def bounded_receive() -> dict[str, Any]:
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            request = Request(request.scope, bounded_receive)
            async with request.form(max_files=1, max_fields=8, max_part_size=16384) as form:
                fields = _unique_fields(form.multi_items())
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
                        fields[key] = json.loads(value, object_pairs_hook=_unique_fields)
                return TurnRequest.model_validate(fields), AudioInput(data=data, mime=mime)
        return TurnRequest.model_validate(json.loads(body, object_pairs_hook=_unique_fields)), None
    except (ValueError, RecursionError) as exc:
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


def _speech_source(p: Principal, id: UUID, attempt: UUID) -> tuple[CanonicalSpeech, Any]:
    with engine.begin() as conn:
        u = Sql(conn)
        saved = store.status(u, p, id)
        require(saved.speech_status in {"AVAILABLE", "FAILED"}, "SPEECH_UNAVAILABLE", 503)
        u.run("""UPDATE turns SET context_ref=coalesce(context_ref,'{}'::jsonb)
                 || jsonb_build_object('speech_attempt',CAST(:attempt AS text))
                 WHERE actor_id=:owner AND client_turn_id=:key""", owner=p.user_id, key=id, attempt=str(attempt))
        info = store.lookup(u, p, id)["safe_result"]
        is_review = len(saved.cards) == 1 and saved.cards[0].kind == "REVIEW"
        speech_text = (
            saved.text
            if _agent_ready() and saved.text and not is_review
            else spoken_summary(info["locale"], saved)
        )
        return CanonicalSpeech(text=speech_text), info["locale"]


def _speech_finished(p: Principal, id: UUID, attempt: UUID, success: bool) -> None:
    # A newer play request supersedes an older one. Recheck ownership and
    # retention after the provider returns, before releasing audio.
    with engine.begin() as conn:
        u = Sql(conn)
        store.status(u, p, id)
        written = u.run(
            """UPDATE turns SET context_ref=context_ref-'speech_attempt',
               safe_result=jsonb_set(safe_result,'{result,speech_status}',to_jsonb(CAST(:status AS text)))
               WHERE actor_id=:owner AND client_turn_id=:key AND status='COMPLETED'
               AND context_ref->>'speech_attempt'=:attempt AND safe_result IS NOT NULL
               AND history_deleted_at IS NULL AND history_expires_at>clock_timestamp()
               AND expires_at>clock_timestamp()""",
            status="AVAILABLE" if success else "FAILED", owner=p.user_id, key=id, attempt=str(attempt),
        )
        require(written == 1, "STALE_TURN", 409)


@router.post("/wishu/turns/{id}/speech")
async def speech(id: UUID, p: Principal = Depends(principal)) -> Response:
    attempt = uuid4()
    text, locale = await run_in_threadpool(_speech_source, p, id, attempt)
    try:
        if not gateway.speaker:
            raise ProviderError("UNAVAILABLE")
        from intelligence.telemetry import measure
        with measure(gateway.speaker):
            audio = await asyncio.wait_for(gateway.speaker.synthesize(text, locale, monotonic() + 10), 10)
        if not audio:
            raise ProviderError("INVALID_SCHEMA")
    except (TimeoutError, ProviderError) as exc:
        await run_in_threadpool(_speech_finished, p, id, attempt, False)
        raise Fault("SPEECH_UNAVAILABLE", 503) from exc
    await run_in_threadpool(_speech_finished, p, id, attempt, True)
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
