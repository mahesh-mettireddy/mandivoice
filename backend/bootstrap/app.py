"""The only web composition root. No import from the Round 2 server."""

import logging
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

from fastapi import Depends, FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import Response

from adapters import (
    agreement_http,
    buyer_http,
    farmer_http,
    identity_http,
    operations_http,
    review_http,
    voice_review,
    wishu_http,
)
from adapters.access import Sql, engine, principal
from adapters.audio_codec import CONFIRMATION_BYTES
from adapters.http_boundary import loopback_host, secure_origin
from intelligence.telemetry import Attempt, attempts
from intelligence.history import history_days
from shared.core import Fault, Principal

logger = logging.getLogger("mandivoice")
public = secure_origin(os.getenv("PUBLIC_BASE_URL", "").rstrip("/"))
static = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend/dist")).resolve()
prefix = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    history_days()
    yield
    engine.dispose()


app = FastAPI(
    title="MandiVoice powered by Wishu",
    version="1.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
for module in (
    identity_http,
    buyer_http,
    farmer_http,
    agreement_http,
    review_http,
    operations_http,
    wishu_http,
    voice_review,
):
    app.include_router(module.router, prefix=prefix)


def error(req: Request, code: str, status: int, **extra: Any) -> JSONResponse:
    return JSONResponse(
        {
            "code": code,
            "request_id": req.state.request_id,
            "message_key": code.lower(),
            "retryable": status in (429, 503) or code == "RETRY",
            **extra,
        },
        status_code=status,
    )


@app.exception_handler(Fault)
async def domain_fault(req: Request, exc: Fault) -> Response:
    return error(req, exc.code, exc.status, **(exc.detail or {}))


@app.exception_handler(RequestValidationError)
async def invalid(req: Request, exc: RequestValidationError) -> Response:
    fields = {
        str(e["loc"][1]): "invalid"
        for e in exc.errors()
        if len(e["loc"]) >= 2 and e["type"] != "extra_forbidden"
    }
    return error(req, "INVALID_INPUT", 422, field_errors=fields)


@app.exception_handler(HTTPException)
async def http_error(req: Request, exc: HTTPException) -> Response:
    return error(req, "NOT_FOUND" if exc.status_code == 404 else "REQUEST_ERROR", exc.status_code)


@app.exception_handler(SQLAlchemyError)
async def db_error(req: Request, exc: SQLAlchemyError) -> Response:
    if isinstance(exc, IntegrityError):
        return error(req, "CONFLICT", 409)
    if getattr(getattr(exc, "orig", None), "sqlstate", None) in ("55P03", "40P01", "40001"):
        return error(req, "RETRY", 409)
    return error(req, "DATABASE_UNAVAILABLE", 503)


def log_metric(request_id: str, route: str, status: int, elapsed: int, events: list[Attempt]) -> None:
    try:
        with engine.begin() as c:
            u = Sql(c)
            u.run(
                """INSERT INTO request_metrics(request_id,route_kind,status,duration_ms)
                VALUES (:rid,:route,:status,:elapsed)""",
                rid=request_id,
                route=route,
                status=status,
                elapsed=elapsed,
            )
            for metric in events:
                u.run("""INSERT INTO request_metrics(request_id,route_kind,status,duration_ms,provider,
                          error_category,fallback_count,tokens_in,tokens_out)
                         VALUES (:rid,:route,:status,:elapsed,:source,:error,:fallback,:incoming,:outgoing)""",
                      rid=uuid4(),route=route,status=502 if metric.error else 200,elapsed=metric.duration_ms,
                      source=metric.provider,error=metric.error,fallback=metric.fallback,
                      incoming=metric.tokens_in,outgoing=metric.tokens_out)
            if int(request_id[-3:], 16) % 128 == 0:
                u.run("DELETE FROM request_metrics WHERE id IN (SELECT id FROM request_metrics WHERE created_at<clock_timestamp()-interval '7 days' ORDER BY created_at LIMIT 500 FOR UPDATE SKIP LOCKED)")
    except SQLAlchemyError:
        logger.warning("telemetry unavailable")


@app.middleware("http")
async def boundary(req: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    rid = req.state.request_id = str(uuid4())
    start = monotonic()
    host = req.headers.get("host", "")
    origin = req.headers.get("origin")
    if public:
        allowed = {public}
    else:
        allowed = {f"http://{host}"} if loopback_host(req.url.hostname) else set()
    if not allowed or (public and host != public.split("://")[-1]):
        return error(req, "INVALID_HOST", 403)
    if req.method not in ("GET", "HEAD", "OPTIONS"):
        if origin not in allowed:
            return error(req, "INVALID_ORIGIN", 403)
        size = req.headers.get(
            "content-length",
            "0" if (req.method in {"DELETE", "POST"} and "transfer-encoding" not in req.headers) else "",
        )
        if req.url.path.endswith("/wishu/turn"):
            maximum = 5500000
        elif req.url.path.endswith("/voice/recording"):
            maximum = CONFIRMATION_BYTES
        else:
            maximum = 131072
        if not size.isdigit() or len(size) > 10 or int(size) > maximum or "transfer-encoding" in req.headers:
            return error(req, "INVALID_SIZE", 413)
    events: list[Attempt] = []
    token = attempts.set(events)
    try:
        response = await call_next(req)
    # At the HTTP boundary return a safe error without request or exception contents.
    except Exception as exc:  # noqa: BLE001
        logger.error("request=%s type=%s", rid, type(exc).__name__)
        response = error(req, "INTERNAL", 500)
    finally:
        attempts.reset(token)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Request-ID": rid,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Permissions-Policy": "microphone=(self), camera=()",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        }
    )
    route = getattr(req.scope.get("route"), "path", "")
    # Included routers can return a relative route template. Never store the actual URL.
    if route.startswith("/") and req.url.path.startswith(prefix + "/") and not route.startswith(prefix + "/") and route != "/{path:path}":
        route = prefix + route
    if route.startswith(prefix) and "/health/" not in route and (events or response.status_code != 503):
        await run_in_threadpool(
            log_metric, rid, route, response.status_code, int(1000 * (monotonic() - start)), events
        )
    return response


@app.get(prefix + "/health/live")
def live() -> dict[str, str | bool]:
    status: dict[str, str | bool] = {"status": "ok", "service": "mandivoice"}
    if os.getenv("APP_ENV") == "local" and not public and not os.getenv("K_SERVICE"):
        if os.getenv("DISPOSABLE_DATABASE") == "true":
            status["disposable"] = True
            revision = os.getenv("APP_REVISION", "")
            if re.fullmatch("[a-f0-9]{40}", revision):
                status["revision"] = revision
    return status


@app.get(prefix + "/health/ready")
def ready(p: Principal = Depends(principal)) -> dict[str, str]:
    with engine.begin() as c:
        Sql(c).one("SELECT id FROM users LIMIT 1")
        Sql(c).one("SELECT voice_action_key FROM turns LIMIT 1")
    return {"status": "ready"}


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str) -> Response:
    if path == "api" or path.startswith("api/"):
        raise Fault("NOT_FOUND", 404)
    asset = (static / path).resolve()
    if not asset.is_relative_to(static):
        raise Fault("NOT_FOUND", 404)
    if not asset.is_file():
        asset = static / "index.html"
    if not asset.is_file():
        raise Fault("UI_NOT_BUILT", 503)
    return FileResponse(asset)


@app.websocket(prefix + "/wishu/live")
async def live_voice(ws: WebSocket) -> None:
    from adapters.wishu_live import endpoint
    await endpoint(ws,public)
