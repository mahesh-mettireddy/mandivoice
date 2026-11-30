"""FastAPI application: middleware, readiness, market, voice, agent turn, speech (V1 routes)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import clock, i18n
from .. import db as dbm
from ..agent import planner
from ..agent.loop import run_turn
from ..config import constrained_memory, settings
from ..domain.resolve import resolve_commodity, resolve_place
from ..domain.units import DomainError
from ..services.ratelimit import limiter
from ..tools.market_tools import market_service
from ..tools.registry import Caller, run_tool
from ..voice.asr import AsrBadAudio, AsrBusy
from ..voice.engine import asr, tts
from ..voice.tts import TtsBusy, TtsUnavailable
from . import deps
from .auth_routes import me_router
from .auth_routes import router as auth_router
from .deal_routes import router as deal_router
from .deps import caller_from, client_ip, domain_http, get_conn

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
                               "script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
}


def _warm_llm() -> None:
    """Evaluate the static few-shot prefix once so every later turn only pays for its own few tokens (MV-05)."""
    planner.WARM["state"] = "warming"
    for _ in range(150):
        if planner.llm_ready(force=True):
            try:
                planner.llm_choose("warm up", False, False, False, [], ["get_market_prices", "ask", "respond"], visitor=False, timeout=400)
                planner.WARM["state"] = "ready"
            except Exception:  # noqa: BLE001
                planner.WARM["state"] = "failed"
            return
        time.sleep(2)
    planner.WARM["state"] = "failed"

def _background_start() -> None:
    """Download any missing pinned model, then warm each one. CPU-heavy warm-ups run one after another, the language
    model first, so a cold start does not make every component fight for the same four cores (MV-05)."""
    from ..models import manager

    def safe(fn, *a) -> None:
        try:
            fn(*a)
        except Exception:  # noqa: BLE001
            pass

    try:
        ids = manager.needed_ids()
    except FileNotFoundError:
        ids = []
    llm_done = threading.Event()

    def warm_llm_then_signal() -> None:
        try:
            _warm_llm()
        finally:
            llm_done.set()

    if not ids:
        threading.Thread(target=warm_llm_then_signal, daemon=True).start()
    for mid in ids:
        if settings.auto_download:
            safe(manager.ensure, mid)
        if mid == "llm":
            threading.Thread(target=warm_llm_then_signal, daemon=True).start()
        elif mid.startswith("asr-") and asr.named(mid[4:]).available():
            if asr.named(mid[4:]) is not asr.default and constrained_memory():
                continue  # loaded on first use and released afterwards on small machines
            llm_done.wait(timeout=420)
            safe(asr.named(mid[4:]).warm)
        elif mid.startswith("tts-"):
            code = {"tts-english": "en", "tts-hindi": "hi", "tts-telugu": "te"}[mid]
            # downloaded always, but warmed into memory only when preloaded (small machines load the rest on first use)
            if tts.available(code) and code in [c.strip() for c in settings.tts_preload.split(",")]:
                llm_done.wait(timeout=420)
                safe(tts.warm, code)
    if not ids and asr.available():
        llm_done.wait(timeout=420)
        safe(asr.warm)

def _purge_visitors() -> None:
    """Physically delete expired visitor conversations, messages and tool executions (R-AGT-01.3)."""
    with dbm.db() as c:
        now = clock.iso()
        with dbm.tx(c):
            ids = [r[0] for r in c.execute("SELECT id FROM conversations WHERE user_id IS NULL AND expires_at < ?", (now,))]
            for cid in ids:
                c.execute("DELETE FROM tool_executions WHERE conversation_id=?", (cid,))
                c.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
                c.execute("DELETE FROM conversations WHERE id=?", (cid,))


def _purge_loop() -> None:
    while True:
        time.sleep(3600)
        try:
            _purge_visitors()
        except Exception:  # noqa: BLE001
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    with dbm.db() as c:
        dbm.migrate(c)
        try:
            market_service.import_snapshot(c)
        except Exception:  # noqa: BLE001
            pass
    _purge_visitors()
    threading.Thread(target=_background_start, daemon=True).start()
    threading.Thread(target=_purge_loop, daemon=True).start()
    yield


app = FastAPI(title="MandiVoice", version="0.1.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


def _hostname(h: str | None) -> str:
    h = h or ""
    if h.startswith("["):
        return h[1:].split("]")[0]
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


@app.middleware("http")
async def guard(request: Request, call_next):
    host = _hostname(request.headers.get("host"))
    pub = urlparse(settings.public_base_url).hostname if settings.public_base_url else None
    allowed_hosts = {"localhost", "127.0.0.1", "::1", "host.docker.internal", "app", "testserver"} | ({pub} if pub else set())
    if host and host not in allowed_hosts and not deps.is_private_ip_literal(host):
        return JSONResponse({"error": {"code": "FORBIDDEN", "message": "host not allowed"}}, status_code=400)
    if request.method in ("POST", "PATCH", "DELETE", "PUT"):
        origin = request.headers.get("origin")
        if origin and (urlparse(origin).netloc != request.headers.get("host")):
            return JSONResponse({"error": {"code": "FORBIDDEN", "message": "cross-origin request rejected"}}, status_code=403)
    vid = request.cookies.get("mv_visitor")
    new_cookie = None
    if not vid or len(vid) < 20:
        vid, new_cookie = secrets.token_urlsafe(24), True
    request.state.visitor_id = vid
    response = await call_next(request)
    if new_cookie:
        response.set_cookie("mv_visitor", vid, httponly=True, samesite="lax", max_age=86400 * 7, path="/")
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    return response


app.include_router(auth_router)
app.include_router(me_router)
app.include_router(deal_router)


@app.exception_handler(DomainError)
async def domain_error(_: Request, e: DomainError):
    h = domain_http(e)
    return JSONResponse(h.detail, status_code=h.status_code)


@app.exception_handler(HTTPException)
async def http_error(_: Request, e: HTTPException):
    detail = e.detail if isinstance(e.detail, dict) and "error" in e.detail else {"error": {"code": "HTTP_ERROR", "message": str(e.detail)}}
    return JSONResponse(detail, status_code=e.status_code)


# ---------------- health / readiness / languages ----------------
@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/readiness")
def readiness(conn=Depends(get_conn)) -> dict[str, Any]:
    llm_ok = planner.llm_ready()
    tts_state = {}
    for code in ("en", "hi", "te"):
        # a voice that is not in TTS_PRELOAD loads on first use, so it counts as ready when its files are present
        preloaded = code in [c.strip() for c in settings.tts_preload.split(",")]
        tts_state[code] = tts.state.get(code) or ("ready" if code in tts._models else (("not_started" if preloaded else "ready") if tts.available(code) else "missing"))
    last = conn.execute("SELECT status, retrieved_at FROM market_fetches ORDER BY retrieved_at DESC LIMIT 1").fetchone()
    return {
        "llm": {"state": ("warming" if planner.WARM["state"] == "warming" else "ready") if llm_ok else ("not_started" if (settings.models_dir / "llm").exists() else "missing"),
                "warm": planner.WARM["state"]},
        "asr": {"state": asr.state if asr.state != "not_started" else ("not_started" if asr.available() else "missing"), "model": asr.model_name, "error": asr.error,
                "by_lang": {code: asr.state_for(code) for code in ("en", "hi", "te")}},
        "tts": tts_state, "db": {"state": "ready"}, "downloads": __import__("app.models.manager", fromlist=["status"]).status(),
        "market": {"state": "ready", "last_fetch": dict(last) if last else None},
    }


@app.get("/api/languages")
def get_languages() -> list[dict[str, Any]]:
    return i18n.languages()


# ---------------- market (visitors allowed) ----------------
def _limit_visitor(request: Request, kind: str, per_min: int, per_hour: int | None, caller: Caller) -> None:
    if caller.authenticated:
        if not limiter.hit(f"u:{kind}:{caller.user_id}", settings.user_turn_per_min if kind == "turn" else settings.user_voice_per_min):
            raise DomainError("RATE_LIMITED", "too many requests")
        return
    ip = client_ip(request)
    if not limiter.hit(f"v:{kind}:ip:{ip}", per_min, per_hour) or not limiter.hit(f"v:{kind}:ck:{request.state.visitor_id}", per_min, per_hour):
        raise DomainError("RATE_LIMITED", "too many requests")


@app.get("/api/market/prices")
def market_prices(request: Request, q: str = "", commodity: str | None = None, state: str | None = None, district: str | None = None,
                  conn=Depends(get_conn)) -> dict[str, Any]:
    caller = caller_from(conn, request)
    _limit_visitor(request, "market", settings.v_market_per_min, settings.v_market_per_hour, caller)
    text = (q or commodity or "")[:120]
    if not commodity:
        cands = resolve_commodity(text, conn)
        if not cands:
            raise DomainError("COMMODITY_UNKNOWN", "commodity not recognised")
        commodity = cands[0]["name"]
    if text and not (state or district):
        p = resolve_place(text, conn)
        state, district = p["state"], p["district"]
    res = run_tool(conn, caller, "get_market_prices", {"commodity": commodity, "state": state, "district": district})
    if not res["ok"]:
        e = res["error"]
        raise DomainError(e["code"], e["message"], providers_tried=e.get("providers_tried", []))
    return res["result"]


@app.get("/api/market/commodities")
def market_commodities(conn=Depends(get_conn)) -> list[dict[str, str]]:
    from ..domain.resolve import _commodities
    return [{"name": e["name"], "en": e["en"][0], "hi": (e.get("hi") or [""])[0], "te": (e.get("te") or [""])[0]} for e in _commodities()]


# ---------------- voice ----------------
@app.post("/api/voice/transcribe")
def transcribe(request: Request, audio: UploadFile = File(...), language: str = Form("en"), conn=Depends(get_conn)) -> dict[str, Any]:
    caller = caller_from(conn, request)
    if language not in {l["code"] for l in i18n.languages()}:
        raise DomainError("VALIDATION_FAILED", "unsupported language")
    _limit_visitor(request, "voice", settings.v_voice_per_min, settings.v_voice_per_hour, caller)
    cap = 5_000_000 if caller.authenticated else settings.v_audio_max_bytes
    data = audio.file.read(cap + 1)
    if len(data) > cap:
        raise HTTPException(413, {"error": {"code": "AUDIO_TOO_LARGE", "message": f"audio larger than {cap} bytes"}})
    if audio.content_type and not audio.content_type.split(";")[0] in ("audio/webm", "audio/ogg", "audio/mp4", "audio/wav", "audio/x-wav", "audio/mpeg", "video/webm", "application/octet-stream"):
        raise HTTPException(415, {"error": {"code": "AUDIO_TYPE", "message": "unsupported audio type"}})
    if not asr.available():
        raise HTTPException(503, {"error": {"code": "ASR_NOT_READY", "message": "speech recognition model is not installed yet"}})
    max_s = 30 if caller.authenticated else settings.v_audio_max_seconds
    try:
        out = asr.transcribe(data, language, max_seconds=max_s)
    except AsrBusy:
        raise HTTPException(503, {"error": {"code": "BUSY", "message": "recognizer is busy"}})
    except AsrBadAudio as e:
        raise HTTPException(422, {"error": {"code": e.code, "message": e.code}})
    # audio bytes are never stored; only the transcript is returned (R-VOICE-06.1)
    return out


class TurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str = "en"
    conversation_id: str | None = None
    source: str = "text"
    asr_low_confidence: bool = False


@app.post("/api/agent/turn")
def agent_turn(body: TurnIn, request: Request, conn=Depends(get_conn)) -> Any:
    caller = caller_from(conn, request)
    if body.language not in {l["code"] for l in i18n.languages()}:
        raise DomainError("VALIDATION_FAILED", "unsupported language")
    _limit_visitor(request, "turn", settings.v_turn_per_min, settings.v_turn_per_hour, caller)
    def execute(connection, progress=None):
        out = run_turn(connection, caller, text=body.text, lang=body.language, conversation_id=body.conversation_id,
                       source=body.source, low_confidence=body.asr_low_confidence, progress=progress)
        out["language_status"] = next(item["status"] for item in i18n.languages() if item["code"] == body.language)
        out["ui_catalog"] = i18n.has_catalog(body.language)
        return out

    if request.headers.get("accept") != "application/x-ndjson":
        return execute(conn)

    async def stream():
        loop = asyncio.get_running_loop()
        events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        listening = threading.Event()
        listening.set()

        def emit(event: dict[str, Any]) -> None:
            if listening.is_set():
                loop.call_soon_threadsafe(events.put_nowait, event)

        def work() -> None:
            try:
                with dbm.db() as connection:
                    out = execute(connection, emit)
                emit({"type": "result", "turn": out})
            except DomainError as exc:
                emit({"type": "error", "code": exc.code})
            except Exception as exc:  # noqa: BLE001 (send a terminal event after headers are committed)
                logging.getLogger(__name__).error("Streaming agent turn failed (%s)", type(exc).__name__)
                emit({"type": "error", "code": "INTERNAL_ERROR"})

        task = asyncio.create_task(run_in_threadpool(work))
        try:
            while True:
                event = await events.get()
                yield json.dumps(jsonable_encoder(event), ensure_ascii=False) + "\n"
                if event["type"] in ("result", "error"):
                    await task
                    break
        finally:
            listening.clear()

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Vary": "Accept"})


def speech_parts(text: str) -> list[str]:
    """Split a reply into a short first sentence (so audio starts quickly) and larger following chunks."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+|\n+", text) if s.strip()]
    if not sentences:
        return [text]
    parts = [sentences[0]]
    for sentence in sentences[1:]:
        if len(parts) > 1 and len(parts[-1]) + len(sentence) < 220:
            parts[-1] = parts[-1] + " " + sentence
        else:
            parts.append(sentence)
    return parts


@app.post("/api/messages/{message_id}/speech")
def message_speech(message_id: str, request: Request, conn=Depends(get_conn), part: int | None = None) -> Response:
    caller = caller_from(conn, request)
    row = conn.execute("SELECT m.speech_text, m.lang, c.user_id, c.visitor_id FROM messages m JOIN conversations c ON c.id=m.conversation_id "
                       "WHERE m.id=? AND m.role='assistant'", (message_id,)).fetchone()
    owned = row and ((caller.user_id and row["user_id"] == caller.user_id) or (not caller.user_id and row["user_id"] is None and row["visitor_id"] == caller.visitor_id))
    if not owned:
        raise DomainError("NOT_FOUND", "message not found")
    if caller.authenticated or (part is not None and part > 0):  # one visitor hit per reply, not per part
        pass
    else:
        if not limiter.hit(f"v:speech:ip:{client_ip(request)}", settings.v_speech_per_min) or not limiter.hit(f"v:speech:ck:{caller.visitor_id}", settings.v_speech_per_min):
            raise DomainError("RATE_LIMITED", "too many requests")
    text = row["speech_text"]
    if part is not None:
        parts = speech_parts(text)
        if part < 0 or part >= len(parts):
            return Response(status_code=204)
        text = parts[part]
    try:
        wav = tts.synthesize(text, row["lang"])
    except TtsUnavailable:
        raise HTTPException(503, {"error": {"code": "TTS_NOT_READY", "message": "no voice installed for this language yet"}})
    except TtsBusy:
        raise HTTPException(503, {"error": {"code": "BUSY", "message": "speech is busy"}})
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.get("/api/turns/{turn_id}/trace")
def turn_trace(turn_id: str, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    caller = caller_from(conn, request)
    row = conn.execute("SELECT c.user_id, c.visitor_id FROM messages m JOIN conversations c ON c.id=m.conversation_id WHERE m.turn_id=? LIMIT 1", (turn_id,)).fetchone()
    owned = row and ((caller.user_id and row["user_id"] == caller.user_id) or (not caller.user_id and row["user_id"] is None and row["visitor_id"] == caller.visitor_id))
    if not owned:
        raise DomainError("NOT_FOUND", "turn not found")
    from ..agent.loop import _trace_rows
    return {"turn_id": turn_id, "trace": _trace_rows(conn, turn_id)}


@app.get("/api/credits")
def credits() -> dict[str, Any]:
    return {"project_licence": "Apache-2.0", "items": [
        {"name": "Agmarknet market prices", "licence": "Government Open Data License - India", "note": "Published on data.gov.in; served via api.dharun.dev"},
        {"name": "Qwen3-1.7B (GGUF by ggml-org)", "licence": "Apache-2.0"},
        {"name": "faster-whisper / Whisper small (Systran CTranslate2)", "licence": "MIT"},
        {"name": "Indic Tiny TTS (Sulabh Katiyar)", "licence": "CC-BY-4.0", "note": "Voices trained on AI4Bharat Rasa (CC-BY-4.0); Vocos (MIT); Matcha-TTS (MIT)"},
        {"name": "llama.cpp", "licence": "MIT"}]}


# ---------------- static SPA ----------------
def mount_static() -> None:
    d = Path(settings.static_dir)
    if not d.exists():
        return

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> Response:
        if path.startswith("api/"):
            raise HTTPException(404, {"error": {"code": "NOT_FOUND", "message": "no such route"}})
        f = (d / path).resolve()
        if path and f.is_file() and str(f).startswith(str(d.resolve())):
            return FileResponse(f)
        return FileResponse(d / "index.html", headers={"Cache-Control": "no-cache"})


mount_static()
