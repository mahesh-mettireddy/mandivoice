"""CauseCall voice_gateway/voice_live bridge adapted for Wishu. No authorization tool."""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
from contextlib import asynccontextmanager, suppress
from typing import Any
from uuid import UUID, uuid4

from fastapi import WebSocket
from starlette.concurrency import run_in_threadpool

from adapters import wishu_store as store
from adapters.access import Sql, engine
from adapters.ai_provider import (
    DEFAULT_GEMINI_LIVE_MODEL,
    allow_paid_providers,
    resolved_provider,
    voice_session_max_seconds,
)
from adapters.google_agent import _json_safe
from adapters.http_boundary import loopback_host
from adapters.identity_http import authenticate, check_csrf
from intelligence.agent_tools import (
    AGENT_SYSTEM_RULES,
    AgentTurnEffects,
    execute_agent_tool,
    tool_declarations,
)
from intelligence.contracts import AgentTurnResult, Locale, TurnRequest
from intelligence.dialogue import spoken_summary
from intelligence.tools import missing
from shared.core import Fault, Principal, require

MODEL = "gemini-live-2.5-flash-native-audio"
ACTIVE: set[UUID] = set()


def enabled() -> bool:
    mode = os.getenv("AI_PROVIDER", "").strip().lower()
    if mode in {"offline", "ollama"}:
        return False
    if mode == "gemini":
        return bool(os.getenv("GEMINI_API_KEY", "").strip())
    if mode == "vertex":
        return allow_paid_providers() and os.getenv("WISHU_LIVE") == "1" and bool(os.getenv("GOOGLE_CLOUD_PROJECT"))
    # Legacy compatibility for existing Vertex integration tests (never active in Compose offline default).
    return os.getenv("WISHU_LIVE") == "1" and bool(os.getenv("GOOGLE_CLOUD_PROJECT"))


def config(language: str, context_summary: str | None = None, role: str | None = None) -> Any:
    from google.genai import types as t

    silence_ms = int(os.getenv("WISHU_LIVE_SILENCE_MS", "1500"))
    decls = [t.FunctionDeclaration(**d) for d in tool_declarations(role or "SELLER")]
    instruction = (
        f"{AGENT_SYSTEM_RULES}\n\n"
        f"VOICE LIVE INSTRUCTIONS:\n"
        f"- Speak naturally, warmly, and concisely (usually 1-3 short sentences) in {language}, "
        "or follow English, Hindi, or Telugu automatically as the speaker switches.\n"
        "- For casual greetings or general conversation, reply naturally without unnecessary tool calls.\n"
        "- Use your tools directly for crop prices, drafts, buyer goals, marketplace search, calculations, offers, and reviews.\n"
        "- Never claim a listing is published, an offer is submitted, or an agreement is committed; when a prepare_* tool returns "
        "REVIEW_REQUIRED_ON_SCREEN, direct the user to tap Review & Approve on screen.\n"
        "- Only acknowledge newly updated fields cleanly and ask naturally for missing details."
    )
    if context_summary:
        instruction += f"\n\nCURRENT SESSION CONTEXT (AUTHORITATIVE POSTGRESQL MEMORY):\n{context_summary}"
    return t.LiveConnectConfig(
        response_modalities=[t.Modality.AUDIO],
        speech_config=t.SpeechConfig(
            voice_config=t.VoiceConfig(
                prebuilt_voice_config=t.PrebuiltVoiceConfig(voice_name=os.getenv("WISHU_LIVE_VOICE", "Kore"))
            )
        ),
        input_audio_transcription=t.AudioTranscriptionConfig(),
        output_audio_transcription=t.AudioTranscriptionConfig(),
        realtime_input_config=t.RealtimeInputConfig(
            automatic_activity_detection=t.AutomaticActivityDetection(
                disabled=False,
                silence_duration_ms=silence_ms,
                end_of_speech_sensitivity=t.EndSensitivity.END_SENSITIVITY_HIGH,
            ),
            activity_handling=t.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
        ),
        system_instruction=instruction,
        tools=[t.Tool(function_declarations=decls)],
    )


@asynccontextmanager
async def connect(language: str, context_summary: str | None = None, role: str | None = None):
    from google import genai

    cfg = config(language, context_summary, role)
    mode = resolved_provider()
    if mode == "gemini":
        api_key = os.environ["GEMINI_API_KEY"].strip()
        live_model = os.getenv("GEMINI_LIVE_MODEL", DEFAULT_GEMINI_LIVE_MODEL).strip() or DEFAULT_GEMINI_LIVE_MODEL
        async with genai.Client(api_key=api_key).aio as client:
            async with client.live.connect(model=live_model, config=cfg) as session:
                yield session
        return
    async with genai.Client(
        vertexai=True,
        project=os.environ["GOOGLE_CLOUD_PROJECT"],
        location=os.getenv("WISHU_LIVE_REGION", "us-central1"),
    ).aio as client:
        async with client.live.connect(
            model=os.getenv("WISHU_LIVE_MODEL", MODEL), config=cfg
        ) as session:
            yield session


_DEFAULT_CONNECT = connect


def _save_live_memory(
    p: Principal,
    locale: Locale,
    user_text: str,
    assistant_text: str,
    topic: str | None,
    tool_log: list[dict[str, Any]],
) -> None:
    if not (user_text or assistant_text):
        return
    with engine.begin() as conn:
        u = Sql(conn)
        if user_text:
            store.record_memory(
                u,
                p,
                channel="LIVE",
                speaker="USER",
                locale=locale,
                content=user_text,
                topic=topic,
                tool_calls=tool_log or None,
            )
        if assistant_text:
            store.record_memory(
                u,
                p,
                channel="LIVE",
                speaker="ASSISTANT",
                locale=locale,
                content=assistant_text,
                topic=topic,
            )
        patch: dict[str, Any] = {"last_locale": locale}
        if topic:
            patch["last_topic_crop"] = topic
        tools_used = ", ".join(str(x.get("tool")) for x in tool_log[-3:] if x.get("tool"))
        summary = f"Active locale={locale}; topic={topic or 'general'}; recent_actions={tools_used or 'live_voice'}."
        store.update_memory_state(u, p, summary=summary, patch=patch)


def login(token: str, csrf: str):
    check_csrf(token, csrf)
    with engine.begin() as conn:
        u = Sql(conn)
        p = authenticate(u, token)
        context = store.tasks(u, p)
        context_summary = store.live_context_brief(u, p, context.get("active_task"))
        profile = u.one("SELECT language FROM profiles WHERE user_id=:owner", owner=p.user_id)
        if not profile:
            raise ValueError("Profile required")
        return p, context, profile["language"], context_summary


def guard(p: Principal, cancel: UUID | None = None):
    with engine.begin() as conn:
        u = Sql(conn)
        store.session(u, p)
        if cancel:
            store.status(u, p, cancel, True)


class Bridge:
    def __init__(self, ws: WebSocket, live: Any, p: Principal, context: dict, locale: Locale):
        self.ws, self.live, self.p, self.locale = ws, live, p, locale
        self.generation, self.task = context["generation"], context["active_task"]
        self.turns = 0
        self.pending: UUID | None = None
        self.review = False
        self.waiting_since = 0.0
        self.replied = False
        self.cancelled_calls: set[Any] = set()
        self._last_fields: dict[str, Any] = {}
        self._live_topic: str | None = None
        self._live_tools: list[dict[str, Any]] = []
        self.frames: asyncio.Queue[bytes] = asyncio.Queue(maxsize=64)

    async def capture(self):
        while True:
            data = await self.ws.receive_bytes()
            require(len(data) == 1024, "BAD_FRAME")
            if self.frames.full():
                with suppress(asyncio.QueueEmpty):
                    self.frames.get_nowait()
            self.frames.put_nowait(data)

    async def upload(self):
        from google.genai import types as t

        while True:
            frame = await self.frames.get()
            if not self.review:
                await self.live.send_realtime_input(
                    audio=t.Blob(data=frame, mime_type="audio/pcm;rate=16000")
                )

    async def heartbeat(self):
        while True:
            await asyncio.sleep(5)
            await run_in_threadpool(guard, self.p)

    def _structured_state(self, result: Any) -> dict[str, Any]:
        confirmed: dict[str, Any] = {}
        updated: dict[str, Any] = {}
        missing_fields: list[str] = []
        next_question: str | None = None
        cards = getattr(result, "cards", None) or []
        if cards and cards[0].kind in {"PRODUCE_DRAFT", "GOAL"}:
            data = cards[0].data or {}
            if cards[0].kind == "PRODUCE_DRAFT":
                fields = data.get("fields") or {}
                raw = {
                    "commodity": data.get("commodity"),
                    "qty_kg": fields.get("qty_kg"),
                    "ask_rate_paise_per_kg": fields.get("ask_rate_paise_per_kg"),
                    "ready_on": str(fields["ready_on"]) if fields.get("ready_on") else None,
                    "available_until": str(fields["available_until"])[:10] if fields.get("available_until") else None,
                    "locality_id": str(fields["locality_id"]) if fields.get("locality_id") else None,
                    "pickup_mode": fields.get("pickup_mode"),
                    "divisible": fields.get("divisible"),
                }
                confirmed = {k: v for k, v in raw.items() if v is not None}
                missing_fields = store._missing_task_fields(fields, "PRODUCE_DRAFT")
                next_question = missing(fields, True, self.locale) if missing_fields else None
            else:
                raw = {
                    "commodity": data.get("commodity"),
                    "qty_kg": data.get("qty_kg"),
                    "budget_mode": data.get("budget_mode"),
                    "budget_paise": data.get("budget_paise"),
                    "locality_scope": (data.get("locality_scope") or {}).get("mode") if isinstance(data.get("locality_scope"), dict) else None,
                    "needed_by": str(data["needed_by"]) if data.get("needed_by") else None,
                    "pickup_mode": data.get("pickup_mode"),
                    "grade_policy": (data.get("grade_policy") or {}).get("mode") if isinstance(data.get("grade_policy"), dict) else None,
                    "allow_multiple": data.get("allow_multiple"),
                }
                confirmed = {k: v for k, v in raw.items() if v is not None}
                missing_fields = store._missing_task_fields(data, "GOAL")
                next_question = missing(data, False, self.locale) if missing_fields else None
            updated = {k: v for k, v in confirmed.items() if self._last_fields.get(k) != v}
            self._last_fields = dict(confirmed)
        return {
            "task_revision": result.task_ref.revision if result.task_ref else None,
            "confirmed_fields": confirmed,
            "updated_fields": updated,
            "missing_fields": missing_fields,
            "next_question": next_question,
        }

    def _resync(self, active: Any = None) -> dict[str, Any]:
        with engine.begin() as conn:
            u = Sql(conn)
            if active is not None:
                return store.set_active_task(u, self.p, active)
            return store.tasks(u, self.p)

    async def direct_tools(self, calls: list[Any], user_transcript: str) -> None:
        from google.genai import types as t

        eff = AgentTurnEffects(outcome="INFORMATION")
        responses: list[Any] = []
        for c_item in calls:
            cid = getattr(c_item, "id", None)
            if cid is not None and cid in self.cancelled_calls:
                self.cancelled_calls.discard(cid)
                continue
            fname = str(getattr(c_item, "name", "") or "")
            fargs = dict(getattr(c_item, "args", None) or {})
            tool_res = await execute_agent_tool(
                fname,
                fargs,
                self.p,
                self.locale,
                current_task=self.task,
                effects=eff,
            )
            if eff.task_ref is not None:
                self.task = eff.task_ref
            if cid is not None and cid in self.cancelled_calls:
                self.cancelled_calls.discard(cid)
                continue
            responses.append(t.FunctionResponse(id=cid, name=fname, response=_json_safe(tool_res)))

        if eff.topic:
            self._live_topic = eff.topic
        if eff.tool_log:
            self._live_tools.extend(eff.tool_log)

        if eff.cards or eff.task_ref or eff.proposal_id:
            if eff.task_ref is not None:
                fresh = await run_in_threadpool(self._resync, eff.task_ref)
                self.generation = fresh["generation"]
                self.task = eff.task_ref or fresh["active_task"]
            self.review = bool(eff.proposal_id or eff.outcome == "APPROVAL_REQUIRED")
            detail_bits = [eff.topic or "Wishu", eff.outcome.lower()]
            if eff.cards:
                first_data = eff.cards[0].data or {}
                raw_fields = first_data.get("fields")
                f_obj = raw_fields if isinstance(raw_fields, dict) else first_data
                crop_name = first_data.get("commodity")
                qty = f_obj.get("qty_kg") if isinstance(f_obj, dict) else None
                rate = f_obj.get("ask_rate_paise_per_kg") if isinstance(f_obj, dict) else None
                if crop_name:
                    detail_bits = [str(crop_name)]
                if isinstance(qty, int):
                    detail_bits.append(f"{qty} kg")
                if isinstance(rate, int):
                    detail_bits.append(f"₹{rate // 100}/kg" if rate % 100 == 0 else f"₹{rate / 100:.2f}/kg")
            summary = " · ".join(detail_bits) + " updated."
            turn_obj = AgentTurnResult(
                client_turn_id=uuid4(),
                generation=self.generation,
                request_id=uuid4(),
                outcome=eff.outcome,
                text=summary,
                task_ref=self.task,
                cards=eff.cards,
                proposal_id=eff.proposal_id,
                transcript=user_transcript or None,
            )
            await self.ws.send_json({"type": "artifact", "turn": turn_obj.model_dump(mode="json")})

        if responses:
            await self.live.send_tool_response(function_responses=responses)
            self.replied = True

    async def tool(self, call: Any, transcript: str):
        from google.genai import types as t

        from adapters.wishu_http import process

        payload: dict[str, Any] = {
            "outcome": "CLARIFICATION",
            "message": "Please ask for a clear repeat. Nothing changed.",
            "task_revision": self.task.revision if self.task else None,
            "confirmed_fields": dict(self._last_fields),
            "updated_fields": {},
            "missing_fields": [],
            "next_question": None,
        }
        if call.id in self.cancelled_calls:
            self.cancelled_calls.discard(call.id)
            return
        if transcript and not call.args:
            key = self.pending = uuid4()
            req = TurnRequest(
                client_turn_id=key,
                modality="TEXT",
                text=transcript,
                expected_generation=self.generation,
                task_ref=self.task,
                locale_hint=self.locale,
            )
            try:
                result = await process(self.p, req)
            except Fault as exc:
                self.pending = None
                if exc.status == 409 or exc.code in {"STALE_TASK", "STALE_GENERATION", "STALE"}:
                    fresh = await run_in_threadpool(self._resync)
                    self.generation = fresh["generation"]
                    self.task = fresh["active_task"]
                    payload["task_revision"] = self.task.revision if self.task else None
                    payload["message"] = "The record changed on screen. Please repeat or check your active task."
                else:
                    payload["message"] = "That request could not be processed. Please repeat clearly or edit on screen."
                if call.id not in self.cancelled_calls:
                    await self.live.send_tool_response(
                        function_responses=[t.FunctionResponse(id=call.id, name="wishu_turn", response=payload)]
                    )
                    self.replied = True
                self.cancelled_calls.discard(call.id)
                return
            if self.pending != key:
                # Interrupted mid-flight; still preserve DB authority and satisfy Vertex if not cancelled.
                self.generation = result.generation
                self.task = result.task_ref or self.task
                self.review = bool(result.proposal_id or result.outcome == "APPROVAL_REQUIRED")
                await self.ws.send_json({"type": "artifact", "turn": result.model_dump(mode="json")})
                if call.id not in self.cancelled_calls:
                    state = self._structured_state(result)
                    await self.live.send_tool_response(
                        function_responses=[
                            t.FunctionResponse(
                                id=call.id,
                                name="wishu_turn",
                                response={"outcome": result.outcome, "message": spoken_summary(self.locale, result), **state},
                            )
                        ]
                    )
                    self.replied = True
                self.cancelled_calls.discard(call.id)
                return
            self.pending = None
            self.generation = result.generation
            self.task = result.task_ref or self.task
            self.review = bool(result.proposal_id or result.outcome == "APPROVAL_REQUIRED")
            await self.ws.send_json({"type": "artifact", "turn": result.model_dump(mode="json")})
            state = self._structured_state(result)
            payload = {
                "outcome": result.outcome,
                "message": spoken_summary(self.locale, result),
                **state,
            }
        if call.id in self.cancelled_calls:
            self.cancelled_calls.discard(call.id)
            return
        await self.live.send_tool_response(
            function_responses=[t.FunctionResponse(id=call.id, name="wishu_turn", response=payload)]
        )
        self.replied = True

    async def receive(self):
        # Keep state across receive() turn boundaries so tool_call -> turn_complete ->
        # input_transcription(finished=True) never drops an unanswered tool call.
        text, out_text, mem_user, final, spoke, expecting_reply = "", "", "", False, False, False
        call: Any = None
        legacy_worker = False
        worker: asyncio.Task[None] | None = None
        wait_task: asyncio.Task[None] | None = None

        async def cancel_wait():
            nonlocal wait_task
            if wait_task is not None:
                wait_task.cancel()
                with suppress(asyncio.CancelledError):
                    await wait_task
                wait_task = None

        async def fallback_dispatch(group: asyncio.TaskGroup):
            nonlocal call, text, final, worker, expecting_reply, wait_task, legacy_worker
            await asyncio.sleep(3.5)
            if call is not None and (worker is None or worker.done()):
                dispatch_call, transcript = call, text.strip()
                call, text, final, wait_task = None, "", False, None
                self.replied = False
                expecting_reply = True
                legacy_worker = True
                worker = group.create_task(self.tool(dispatch_call, transcript))

        async with asyncio.TaskGroup() as group:
            while self.turns < 50:
                async for msg in self.live.receive():
                    c = msg.server_content
                    if msg.go_away:
                        raise ConnectionError("Provider reconnect required")
                    if msg.tool_call_cancellation or (c and c.interrupted):
                        if msg.tool_call_cancellation:
                            for cid in getattr(msg.tool_call_cancellation, "ids", None) or []:
                                self.cancelled_calls.add(cid)
                        await cancel_wait()
                        await self.ws.send_json({"type": "interrupt"})
                        if worker and not worker.done() and legacy_worker:
                            # End this generation cleanly; WS finally handler tombstones the pending claim.
                            raise ConnectionError("Interrupted tool")
                        if msg.tool_call_cancellation or final:
                            text, mem_user, out_text, final = "", "", "", False
                        else:
                            out_text = ""
                        spoke, expecting_reply, self.replied, call = False, False, False, None
                        if msg.tool_call_cancellation:
                            continue
                    if c and c.input_transcription and not self.review:
                        tx = c.input_transcription
                        if final and not call:
                            text = (text + " " + (tx.text or "")).strip() if tx.text else text
                        else:
                            text += tx.text or ""
                        if tx.text:
                            mem_user = (mem_user + tx.text) if not final else (mem_user + " " + tx.text).strip()
                        require(len(text) <= 4000, "INPUT_LIMIT")
                        if tx.finished is True and text.strip():
                            final = True
                            await self.ws.send_json({"type": "thinking"})
                    if c and getattr(c, "output_transcription", None):
                        otx = c.output_transcription
                        if otx and otx.text:
                            out_text += otx.text
                            await self.ws.send_json({"type": "caption", "user": mem_user.strip(), "assistant": out_text.strip()})
                    if msg.tool_call:
                        calls = msg.tool_call.function_calls or []
                        require(not self.review and len(calls) >= 1, "INVALID_TOOL")
                        if len(calls) == 1 and calls[0].name == "wishu_turn":
                            require(not call, "INVALID_TOOL")
                            call = calls[0]
                            if not final and wait_task is None:
                                wait_task = group.create_task(fallback_dispatch(group))
                        else:
                            await cancel_wait()
                            if not final:
                                await self.ws.send_json({"type": "thinking"})
                            self.replied = False
                            expecting_reply = True
                            legacy_worker = False
                            worker = group.create_task(self.direct_tools(list(calls), mem_user.strip()))
                    if call and final and (worker is None or worker.done()):
                        await cancel_wait()
                        dispatch_call, transcript = call, text.strip()
                        call, text, final = None, "", False
                        self.replied = False
                        expecting_reply = True
                        legacy_worker = True
                        worker = group.create_task(self.tool(dispatch_call, transcript))
                    if c and c.model_turn and (not worker or worker.done()):
                        for part in c.model_turn.parts or []:
                            blob = part.inline_data
                            if blob and blob.data:
                                mime = blob.mime_type or ""
                                require(
                                    (
                                        mime == "audio/pcm"
                                        or (mime.startswith("audio/pcm") and "rate=24000" in mime)
                                    )
                                    and len(blob.data) <= 65536,
                                    "BAD_AUDIO",
                                )
                                await self.ws.send_bytes(blob.data)
                                spoke = True
                    if c and c.turn_complete:
                        replied_before = self.replied
                        just_finished_worker = worker is not None
                        if worker:
                            await worker
                            worker = None
                            legacy_worker = False
                        if call is not None:
                            # Wait for finalized input_transcription in the next receive() loop.
                            continue
                        if spoke or not expecting_reply or replied_before or not just_finished_worker:
                            u_done, a_done = mem_user.strip(), out_text.strip()
                            if (u_done or a_done) and not legacy_worker and self._live_tools is not None:
                                await run_in_threadpool(
                                    _save_live_memory,
                                    self.p,
                                    self.locale,
                                    u_done,
                                    a_done,
                                    self._live_topic,
                                    list(self._live_tools),
                                )
                            self._live_topic = None
                            self._live_tools = []
                            text, out_text, mem_user, final, spoke, expecting_reply, self.replied = (
                                "",
                                "",
                                "",
                                False,
                                False,
                                False,
                                False,
                            )
                            await self.ws.send_json({"type": "complete"})
                            if self.review:
                                await cancel_wait()
                                return
                self.turns += 1
            await cancel_wait()

    async def run(self):
        await self.ws.send_json({"type": "ready"})
        jobs = [asyncio.create_task(fn()) for fn in (self.capture, self.upload, self.receive, self.heartbeat)]
        try:
            done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            for job in done:
                job.result()
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            if self.pending:
                await run_in_threadpool(guard, self.p, self.pending)


async def endpoint(ws: WebSocket, public: str):
    host = ws.headers.get("host", "")
    expected = public or (f"http://{host}" if loopback_host(ws.url.hostname) else "")
    token = ws.cookies.get("mv_session", "")
    if (
        not enabled()
        or not token
        or not expected
        or host != expected.split("://")[-1]
        or ws.headers.getlist("origin") != [expected]
    ):
        await ws.close(1008)
        return
    await ws.accept()
    code = 1011
    try:
        csrf = await asyncio.wait_for(ws.receive_text(), 5)
        require(0 < len(csrf) <= 256, "INVALID_CSRF")
        p, context, locale, context_summary = await run_in_threadpool(login, token, csrf)
        require(p.user_id not in ACTIVE and len(ACTIVE) < 8, "BUSY")
        ACTIVE.add(p.user_id)
        try:
            if connect is _DEFAULT_CONNECT:
                cm = connect(locale, context_summary, p.role)
            else:
                sig = inspect.signature(connect)
                if len(sig.parameters) >= 3:
                    cm = connect(locale, context_summary, p.role)
                elif len(sig.parameters) >= 2 and context_summary:
                    cm = connect(locale, context_summary)
                else:
                    cm = connect(locale)
            async with asyncio.timeout(12) as deadline, cm as live:
                deadline.reschedule(asyncio.get_running_loop().time() + voice_session_max_seconds())
                await Bridge(ws, live, p, context, locale).run()
                code = 1000
        finally:
            ACTIVE.discard(p.user_id)
    except Exception as exc:  # noqa: BLE001
        # Never reflect provider credentials, audio, or user text into logs.
        logging.getLogger("mandivoice").info("Live session ended (%s)", type(exc).__name__)
    finally:
        with suppress(Exception):
            await ws.close(code)
