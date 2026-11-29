"""Request helpers: DB connection, caller identity (session or visitor), client IP, error mapping."""
from __future__ import annotations

import hashlib
import ipaddress
from collections.abc import Iterator
from datetime import timedelta

from fastapi import HTTPException, Request

from .. import clock
from .. import db as dbm
from ..config import settings
from ..domain.units import DomainError
from ..tools.registry import Caller

STATUS = {"AUTH_REQUIRED": 401, "FORBIDDEN": 403, "NOT_FOUND": 404, "VALIDATION_FAILED": 422, "CONFLICT": 409, "RATE_LIMITED": 429,
          "DATA_UNAVAILABLE": 200, "INVALID_STATE": 409, "TERMS_CHANGED": 409, "CONTACT_CHANGED": 409, "INVENTORY_UNAVAILABLE": 409,
          "EXPIRED": 409, "SELF_TRADE": 409, "ROUND_LIMIT": 409}


def get_conn() -> Iterator:
    with dbm.db() as c:
        yield c


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    trusted = {p.strip() for p in settings.trusted_proxies.split(",") if p.strip()}
    if peer in trusted:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
    return peer


def session_row(conn, request: Request):
    tok = request.cookies.get("mv_session")
    if not tok:
        return None
    th = hashlib.sha256(tok.encode()).hexdigest()
    row = conn.execute("SELECT s.*, u.handle, u.display_name, u.preferred_lang, u.state, u.district, u.contact_phone FROM sessions s "
                       "JOIN users u ON u.id = s.user_id WHERE s.token_hash=? AND s.expires_at > ? AND s.last_seen_at > ?",
                       (th, clock.iso(), clock.iso(clock.now() - timedelta(hours=12)))).fetchone()
    return row


def caller_from(conn, request: Request) -> Caller:
    row = session_row(conn, request)
    if row:
        return Caller(user_id=row["user_id"], handle=row["handle"], display_name=row["display_name"], language=row["preferred_lang"],
                      state=row["state"], district=row["district"], contact_phone=row["contact_phone"])
    return Caller(visitor_id=getattr(request.state, "visitor_id", None))


def require_user(conn, request: Request) -> Caller:
    c = caller_from(conn, request)
    if not c.authenticated:
        raise HTTPException(401, {"error": {"code": "AUTH_REQUIRED", "message": "sign in required"}})
    return c


def is_private_ip_literal(host: str) -> bool:
    try:
        return ipaddress.ip_address(host.strip("[]")).is_private
    except ValueError:
        return False


def domain_http(e: DomainError) -> HTTPException:
    return HTTPException(STATUS.get(e.code, 400), {"error": {"code": e.code, "message": str(e), **e.extra}})
