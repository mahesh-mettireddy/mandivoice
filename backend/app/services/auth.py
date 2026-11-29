"""Local authentication: Argon2id, opaque hashed sessions, throttling by (handle, IP) (R-AUTH-01..05)."""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
import time
from datetime import timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .. import clock
from .. import db as dbm
from ..domain.units import DomainError, clean_text, normalize_handle, normalize_phone

ph = PasswordHasher()
_DUMMY = ph.hash("not-a-real-password-for-timing")
_fails: dict[tuple[str, str], tuple[int, float]] = {}
LOCK_AFTER, LOCK_SECONDS = 5, 15 * 60
IDLE_HOURS, ABSOLUTE_DAYS = 12, 7


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def register(conn: sqlite3.Connection, *, handle: str, display_name: str, password: str, language: str, state: str | None, district: str | None) -> str:
    h = normalize_handle(handle)
    name = clean_text(display_name, 40)
    if not name:
        raise DomainError("VALIDATION_FAILED", "name is required")
    if not (8 <= len(password) <= 128):
        raise DomainError("VALIDATION_FAILED", "password must be 8 to 128 characters")
    uid = dbm.new_id()
    try:
        with dbm.tx(conn):
            conn.execute("INSERT INTO users(id, handle, display_name, password_hash, preferred_lang, state, district, created_at) VALUES(?,?,?,?,?,?,?,?)",
                         (uid, h, name, ph.hash(password), language, clean_text(state or "", 40) or None, clean_text(district or "", 40) or None, clock.iso()))
            dbm.audit(conn, uid, "user.register", "user", uid)
    except sqlite3.IntegrityError as e:
        raise DomainError("CONFLICT", "that handle is taken") from e
    return uid


def login(conn: sqlite3.Connection, *, handle: str, password: str, ip: str, old_token: str | None) -> tuple[str, str, str]:
    """Returns (user_id, session_token, csrf_token). Unknown and known handles behave the same (R-AUTH-02.3)."""
    try:
        h = normalize_handle(handle)
    except DomainError:
        h = "invalid"
    key = (h, ip)
    cnt, until = _fails.get(key, (0, 0.0))
    if cnt >= LOCK_AFTER and time.time() < until:
        raise DomainError("RATE_LIMITED", "too many attempts, try again later")
    row = conn.execute("SELECT id, password_hash FROM users WHERE handle=?", (h,)).fetchone()
    ok = False
    try:
        ph.verify(row["password_hash"] if row else _DUMMY, password)
        ok = row is not None
    except VerifyMismatchError:
        ok = False
    if not ok:
        cnt += 1
        _fails[key] = (cnt, time.time() + LOCK_SECONDS)
        with dbm.tx(conn):
            dbm.audit(conn, row["id"] if row else None, "auth.login_failed", "user", row["id"] if row else None)
        raise DomainError("AUTH_REQUIRED", "handle or password is not right")
    _fails.pop(key, None)
    tok, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    now = clock.now()
    with dbm.tx(conn):
        if old_token:  # rotate: the previous session of this browser is destroyed (R-AUTH-02.2, R-AUTH-02.5)
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (_sha(old_token),))
        conn.execute("INSERT INTO sessions(token_hash, user_id, csrf_token, created_at, last_seen_at, expires_at) VALUES(?,?,?,?,?,?)",
                     (_sha(tok), row["id"], csrf, clock.iso(now), clock.iso(now), clock.iso(now + timedelta(days=ABSOLUTE_DAYS))))
        dbm.audit(conn, row["id"], "auth.login", "user", row["id"])
    return row["id"], tok, csrf


def logout(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        with dbm.tx(conn):
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (_sha(token),))


def update_profile(conn: sqlite3.Connection, user_id: str, *, display_name: str | None, language: str | None, state: str | None,
                   district: str | None, contact_phone: str | None, clear_phone: bool = False) -> None:
    sets: list[str] = []
    args: list[Any] = []
    if display_name is not None:
        n = clean_text(display_name, 40)
        if not n:
            raise DomainError("VALIDATION_FAILED", "name is required")
        sets.append("display_name=?"); args.append(n)
    if language:
        sets.append("preferred_lang=?"); args.append(language)
    if state is not None:
        sets.append("state=?"); args.append(clean_text(state, 40) or None)
    if district is not None:
        sets.append("district=?"); args.append(clean_text(district, 40) or None)
    if clear_phone:
        sets.append("contact_phone=NULL")
    elif contact_phone:
        sets.append("contact_phone=?"); args.append(normalize_phone(contact_phone))
    if not sets:
        return
    with dbm.tx(conn):
        conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id=?", (*args, user_id))  # column names are constants above
        dbm.audit(conn, user_id, "user.profile_update", "user", user_id, {"fields": [s.split("=")[0] for s in sets]})
