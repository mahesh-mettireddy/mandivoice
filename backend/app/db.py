"""SQLite access. One connection per unit of work; writes use BEGIN IMMEDIATE (design §11)."""
from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import clock
from .config import settings

MIGRATIONS = Path(__file__).parent / "migrations"


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    p = Path(path) if path else settings.app_db
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(p), timeout=5, isolation_level=None, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=5000")
    c.execute("PRAGMA synchronous=FULL")
    return c


@contextmanager
def db(path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    c = connect(path)
    try:
        yield c
    finally:
        c.close()


@contextmanager
def tx(c: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    c.execute("BEGIN IMMEDIATE")
    try:
        yield c
    except BaseException:
        c.execute("ROLLBACK")
        raise
    else:
        c.execute("COMMIT")


@contextmanager
def atomic(c: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Join the caller's transaction if one is open, otherwise start one (BEGIN IMMEDIATE)."""
    if c.in_transaction:
        yield c
    else:
        with tx(c):
            yield c


def migrate(c: sqlite3.Connection) -> None:
    c.execute("CREATE TABLE IF NOT EXISTS schema_migrations(name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    done = {r["name"] for r in c.execute("SELECT name FROM schema_migrations")}
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if f.name in done:
            continue
        c.executescript("BEGIN;" + f.read_text(encoding="utf-8") + ";")
        c.execute("INSERT INTO schema_migrations(name, applied_at) VALUES(?, ?)", (f.name, clock.iso()))
        c.execute("COMMIT")


def new_id() -> str:
    return str(uuid.uuid4())


def audit(c: sqlite3.Connection, actor: str | None, action: str, etype: str | None = None,
          eid: str | None = None, details: dict[str, Any] | None = None) -> None:
    """Written inside the caller's transaction. Never put contact numbers or secrets in details (R-TRD-11.4)."""
    c.execute(
        "INSERT INTO audit_log(ts, actor_user_id, action, entity_type, entity_id, details_json) VALUES(?,?,?,?,?,?)",
        (clock.iso(), actor, action, etype, eid, json.dumps(details or {}, sort_keys=True)),
    )
