from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import clock, db as dbm, i18n
from ..domain.units import DomainError
from ..services import auth
from ..services.ratelimit import limiter
from .deps import client_ip, get_conn, session_row

router = APIRouter(prefix="/api/auth")
me_router = APIRouter(prefix="/api")


def csrf_ok(request: Request, row) -> bool:
    got = request.headers.get("x-csrf-token", "")
    return bool(row) and hmac.compare_digest(got, row["csrf_token"])


def user_json(row) -> dict[str, Any]:
    return {"id": row["user_id"] if "user_id" in row.keys() else row["id"], "handle": row["handle"], "display_name": row["display_name"],
            "preferred_lang": row["preferred_lang"], "state": row["state"], "district": row["district"], "contact_phone": row["contact_phone"]}


class RegisterIn(BaseModel):
    handle: str = Field(min_length=3, max_length=30)
    display_name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=8, max_length=128)
    language: str = "en"
    state: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=40)


class LoginIn(BaseModel):
    handle: str = Field(max_length=60)
    password: str = Field(max_length=128)


def _set_cookie(resp: Response, request: Request, tok: str) -> None:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie("mv_session", tok, httponly=True, samesite="lax", secure=secure, max_age=7 * 86400, path="/")


@router.post("/register")
def register(body: RegisterIn, request: Request, response: Response, conn=Depends(get_conn)) -> dict[str, Any]:
    if not limiter.hit(f"reg:{client_ip(request)}", 10, 30):
        raise DomainError("RATE_LIMITED", "too many registrations")
    if body.language not in {l["code"] for l in i18n.languages()}:
        raise DomainError("VALIDATION_FAILED", "unsupported language")
    uid = auth.register(conn, handle=body.handle, display_name=body.display_name, password=body.password, language=body.language,
                        state=body.state, district=body.district)
    _, tok, csrf = auth.login(conn, handle=body.handle, password=body.password, ip=client_ip(request), old_token=request.cookies.get("mv_session"))
    _set_cookie(response, request, tok)
    row = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return {"authenticated": True, "user": user_json(row), "csrf": csrf}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, conn=Depends(get_conn)) -> dict[str, Any]:
    uid, tok, csrf = auth.login(conn, handle=body.handle, password=body.password, ip=client_ip(request), old_token=request.cookies.get("mv_session"))
    _set_cookie(response, request, tok)
    row = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return {"authenticated": True, "user": user_json(row), "csrf": csrf}


@router.post("/logout")
def logout(request: Request, response: Response, conn=Depends(get_conn)) -> dict[str, bool]:
    row = session_row(conn, request)
    if row and not csrf_ok(request, row):
        raise HTTPException(403, {"error": {"code": "FORBIDDEN", "message": "missing CSRF token"}})
    auth.logout(conn, request.cookies.get("mv_session"))
    response.delete_cookie("mv_session", path="/")
    return {"ok": True}


@router.get("/me")
def me(request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    row = session_row(conn, request)
    if not row:
        return {"authenticated": False}
    now = clock.iso()
    conn.execute("UPDATE sessions SET last_seen_at=? WHERE token_hash=?", (now, row["token_hash"]))
    return {"authenticated": True, "user": user_json(row), "csrf": row["csrf_token"]}


class ProfileIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=60)
    language: str | None = None
    state: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=40)
    contact_phone: str | None = Field(default=None, max_length=20)
    clear_phone: bool = False


@me_router.patch("/me")
def patch_me(body: ProfileIn, request: Request, conn=Depends(get_conn)) -> dict[str, Any]:
    row = session_row(conn, request)
    if not row:
        raise HTTPException(401, {"error": {"code": "AUTH_REQUIRED", "message": "sign in required"}})
    if not csrf_ok(request, row):
        raise HTTPException(403, {"error": {"code": "FORBIDDEN", "message": "missing CSRF token"}})
    if body.language and body.language not in {l["code"] for l in i18n.languages()}:
        raise DomainError("VALIDATION_FAILED", "unsupported language")
    auth.update_profile(conn, row["user_id"], display_name=body.display_name, language=body.language, state=body.state,
                        district=body.district, contact_phone=body.contact_phone, clear_phone=body.clear_phone)
    new = conn.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone()
    return {"authenticated": True, "user": user_json(new), "csrf": row["csrf_token"]}

