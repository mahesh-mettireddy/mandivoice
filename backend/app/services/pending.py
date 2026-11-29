"""Pending actions: agent-proposed gated actions bound to exact arguments and the referenced draft's content hash (D1, R-AGT-06).

A pending action is executed only from an authenticated decision request, in the same transaction as its effect.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from .. import clock
from .. import db as dbm
from ..config import settings
from ..domain.units import DomainError, hash_obj
from ..tools.registry import REGISTRY, Caller, run_tool

# tool -> (ref_type, function that returns the current content hash of the referenced entity)
REF_HASH: dict[str, Callable[[sqlite3.Connection, dict[str, Any]], str | None]] = {}


def create(conn: sqlite3.Connection, user_id: str, tool: str, args: dict[str, Any], ref_type: str, ref_id: str, ref_hash: str,
           turn_id: str | None) -> dict[str, Any]:
    """Create (inside the caller's transaction) a pending action; earlier ones on the same entity are superseded."""
    pid = dbm.new_id()
    exp = clock.plus(minutes=settings.pending_action_minutes)
    full = {**args, "ref_hash": ref_hash}
    h = hash_obj({"tool": tool, "args": full, "user_id": user_id, "pending_id": pid, "expires_at": exp})
    conn.execute("UPDATE pending_actions SET status='SUPERSEDED', decided_at=? WHERE ref_type=? AND ref_id=? AND status='PENDING'", (clock.iso(), ref_type, ref_id))
    conn.execute("INSERT INTO pending_actions(id, user_id, kind, tool_name, args_json, args_hash, status, expires_at, turn_id, ref_type, ref_id, created_at)"
                 " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (pid, user_id, "AGENT", tool, json.dumps(full, sort_keys=True), h, "PENDING", exp, turn_id, ref_type, ref_id, clock.iso()))
    dbm.audit(conn, user_id, "pending.create", "pending_action", pid, {"tool": tool})
    return {"id": pid, "args_hash": h, "expires_at": exp, "tool": tool, "ref_type": ref_type, "ref_id": ref_id}


def supersede_for(conn: sqlite3.Connection, ref_type: str, ref_id: str) -> None:
    """Called by any service that changes a draft (R-AGT-06.4)."""
    conn.execute("UPDATE pending_actions SET status='SUPERSEDED', decided_at=? WHERE ref_type=? AND ref_id=? AND status='PENDING'", (clock.iso(), ref_type, ref_id))


def get_for_user(conn: sqlite3.Connection, user_id: str, pid: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM pending_actions WHERE id=? AND user_id=?", (pid, user_id)).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "action not found")
    return row


def decide(conn: sqlite3.Connection, caller: Caller, pid: str, *, decision: str, args_hash: str, idem_key: str | None,
           extra: dict[str, Any]) -> dict[str, Any]:
    """Approve or reject. One transaction: status change, effect, audit. Repeats return the stored result (R-AGT-06.2)."""
    if decision not in ("approve", "reject"):
        raise DomainError("VALIDATION_FAILED", "decision must be approve or reject")
    with dbm.tx(conn):
        row = get_for_user(conn, caller.user_id or "", pid)
        if row["status"] == "EXECUTED" and decision == "approve":
            return json.loads(row["result_json"] or "{}")
        if row["status"] != "PENDING":
            code = "TERMS_CHANGED" if row["status"] == "SUPERSEDED" else "EXPIRED" if row["status"] == "EXPIRED" else "INVALID_STATE"
            raise DomainError(code, f"action is {row['status'].lower()}")
        if row["expires_at"] < clock.iso():
            conn.execute("UPDATE pending_actions SET status='EXPIRED', decided_at=? WHERE id=?", (clock.iso(), pid))
            raise DomainError("EXPIRED", "this approval expired; ask again")
        if args_hash != row["args_hash"]:
            dbm.audit(conn, caller.user_id, "pending.stale_hash", "pending_action", pid)
            raise DomainError("TERMS_CHANGED", "the terms shown are out of date")
        if decision == "reject":
            conn.execute("UPDATE pending_actions SET status='REJECTED', decided_at=? WHERE id=?", (clock.iso(), pid))
            dbm.audit(conn, caller.user_id, "pending.reject", "pending_action", pid, {"tool": row["tool_name"]})
            return {"status": "REJECTED"}
        args = json.loads(row["args_json"])
        cur_hash = REF_HASH[row["tool_name"]](conn, args) if row["tool_name"] in REF_HASH else None
        if cur_hash is not None and cur_hash != args.get("ref_hash"):
            conn.execute("UPDATE pending_actions SET status='SUPERSEDED', decided_at=? WHERE id=?", (clock.iso(), pid))
            dbm.audit(conn, caller.user_id, "pending.stale_content", "pending_action", pid)
            raise DomainError("TERMS_CHANGED", "the item changed after you were shown it")
        conn.execute("SAVEPOINT effect")
        res = run_tool(conn, caller, row["tool_name"], {**{k: v for k, v in args.items() if k != "ref_hash"}, **extra}, turn_id=row["turn_id"], allow_gated=True)
        if not res["ok"]:
            e = res["error"]
            conn.execute("ROLLBACK TO effect")  # no partial effect survives a failed precondition
            conn.execute("UPDATE pending_actions SET status='FAILED', decided_at=? WHERE id=?", (clock.iso(), pid))
            dbm.audit(conn, caller.user_id, "pending.failed", "pending_action", pid, {"tool": row["tool_name"], "code": e["code"]})
            return {"status": "FAILED", "error": e}
        conn.execute("RELEASE effect")
        out = {"status": "EXECUTED", "tool": row["tool_name"], "result": res["result"]}
        conn.execute("UPDATE pending_actions SET status='EXECUTED', result_json=?, decided_at=? WHERE id=?", (json.dumps(out, default=str), clock.iso(), pid))
        dbm.audit(conn, caller.user_id, "pending.execute", "pending_action", pid, {"tool": row["tool_name"]})
        return out


_ = REGISTRY
