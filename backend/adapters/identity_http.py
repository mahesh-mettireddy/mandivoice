"""M01 HTTP contract. Only login and registration permit unauthenticated writes."""

import os
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from adapters.access import Sql, database, engine, principal
from adapters.http_boundary import local_cookie_transport
from adapters.identity_store import ArgonPasswords, Directory, Sessions, Users, clear_failures, consume
from identity import service
from identity.contracts import Credentials, Localities, Me, Pin, PinLookup, Registration, Update
from shared.core import Principal, Uow, require

check_csrf = service.check_csrf
router = APIRouter(tags=["Identity"])
_hash = ArgonPasswords()
_COOKIE = "mv_session"
_TTL = int(os.getenv("SESSION_TTL_SECONDS", "28800"))
if not 60 <= _TTL <= 86400:
    raise ValueError("SESSION_TTL_SECONDS must be 60..86400")


def _identity(u: Uow) -> service.Identity:
    return service.Identity(Users(u), Sessions(u), Directory(u), _hash, _TTL)


def authenticate(u: Uow, token: str) -> Principal:
    return service.authenticate(Sessions(u), token)


def _limit(request: Request, scope: str, limit: int, username: str | None = None) -> None:
    # Only trusted proxy middleware can supply the peer address, never arbitrary client headers.
    address = request.client.host if request.client else "unknown"
    with engine.begin() as conn:
        u = Sql(conn)
        permit = consume(u, scope, address, limit)
        if permit and username:
            permit = consume(u, "login-name", username, 15)
    require(permit, "RATE_LIMITED", 429)


def _secure(request: Request) -> bool:
    # Development opt-out applies only to HTTP loopback. Never downgrade a hosted cookie.
    return (
        os.getenv("COOKIE_SECURE") != "0"
        or os.getenv("APP_ENV") != "local"
        or not local_cookie_transport(request)
        or bool(os.getenv("K_SERVICE") or os.getenv("PUBLIC_BASE_URL", "").startswith("https://"))
    )


def _session(request: Request, response: Response, result: tuple[Me, str]) -> Me:
    me, token = result
    response.set_cookie(_COOKIE, token, max_age=_TTL, httponly=True, secure=_secure(request), samesite="lax")
    response.headers["Cache-Control"] = "no-store"
    return me


@router.post("/auth/register/localities")
def registration_lookup(data: PinLookup, request: Request, cursor: UUID | None = None) -> Localities:
    _limit(request, "registration-lookup", 120)
    with engine.begin() as conn:
        return Directory(Sql(conn)).lookup(data.pin, cursor)


@router.post("/auth/register", response_model_exclude_none=True)
def register(data: Registration, request: Request, response: Response) -> Me:
    _limit(request, "register", 60)
    with engine.begin() as conn:
        result = _identity(Sql(conn)).register(data, request.cookies.get(_COOKIE))
    return _session(request, response, result)


@router.post("/auth/login", response_model_exclude_none=True)
def login(data: Credentials, request: Request, response: Response) -> Me:
    _limit(request, "login", 120, data.username)
    with engine.begin() as conn:
        u = Sql(conn)
        result = _identity(u).login(data, request.cookies.get(_COOKIE))
        # Retain the IP cap, but do not lock out repeated successful logins.
        clear_failures(u, data.username)
    return _session(request, response, result)


@router.post("/auth/logout")
def logout(
    request: Request, response: Response, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> dict[str, bool]:
    service.logout(Sessions(u), request.cookies[_COOKIE])
    response.delete_cookie(_COOKIE, httponly=True, secure=_secure(request), samesite="lax")
    return {"logged_out": True}


@router.get("/me", response_model_exclude_none=True)
def me(
    request: Request, response: Response, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> Me:
    response.headers["Cache-Control"] = "no-store"
    return _identity(u).profile(p, request.cookies[_COOKIE])


@router.patch("/me/preferences", response_model_exclude_none=True)
def edit(
    data: Update,
    request: Request,
    response: Response,
    p: Principal = Depends(principal),
    u: Uow = Depends(database, scope="function"),
) -> Me:
    response.headers["Cache-Control"] = "no-store"
    return _identity(u).update_preferences(p, data, request.cookies[_COOKIE])


@router.get("/localities")
def localities(
    pin: Pin, cursor: UUID | None = None, p: Principal = Depends(principal), u: Uow = Depends(database, scope="function")
) -> Localities:
    return Directory(u).lookup(pin, cursor)
