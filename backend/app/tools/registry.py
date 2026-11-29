"""Typed tool registry. The only way the agent causes effects (R-TOOL-01.2).

Classes: READ and DRAFT run autonomously, GATED run only from an approved pending action, SYSTEM are never model-visible.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from .. import clock
from .. import db as dbm
from ..domain.units import DomainError


@dataclass
class Caller:
    user_id: str | None = None
    visitor_id: str | None = None
    handle: str | None = None
    display_name: str | None = None
    language: str = "en"
    state: str | None = None
    district: str | None = None
    contact_phone: str | None = None

    @property
    def authenticated(self) -> bool:
        return self.user_id is not None


@dataclass
class Tool:
    name: str
    kind: str  # READ | DRAFT | GATED | SYSTEM
    auth: str  # visitor | user
    model: type[BaseModel]
    handler: Callable[[sqlite3.Connection, Caller, Any], dict[str, Any]]
    summary: str = ""


REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> None:
    REGISTRY[tool.name] = tool


def model_visible(name: str) -> bool:
    t = REGISTRY.get(name)
    return bool(t and t.kind != "SYSTEM")


def run_tool(conn: sqlite3.Connection, caller: Caller, name: str, args: dict[str, Any], *, conversation_id: str | None = None,
             turn_id: str | None = None, allow_gated: bool = False) -> dict[str, Any]:
    """Validate and execute one tool call; always returns {ok, result|error} and records tool_executions."""
    t0 = time.time()
    tool = REGISTRY.get(name)
    decision, status, code, out = "allowed", "ok", None, {}
    try:
        if tool is None or tool.kind == "SYSTEM":
            decision, code = "denied", "FORBIDDEN"
            raise DomainError("FORBIDDEN", "unknown or system tool")
        if tool.auth == "user" and not caller.authenticated:
            decision, code = "denied", "AUTH_REQUIRED"
            raise DomainError("AUTH_REQUIRED", "sign in required")
        if tool.kind == "GATED" and not allow_gated:
            decision, code = "denied", "FORBIDDEN"
            raise DomainError("FORBIDDEN", "gated tools run only from an approved action")
        try:
            parsed = tool.model(**args)
        except ValidationError as e:
            raise DomainError("VALIDATION_FAILED", str(e.errors()[0]["msg"])) from e
        out = tool.handler(conn, caller, parsed)
        result: dict[str, Any] = {"ok": True, "tool": name, "result": out}
    except DomainError as e:
        status, code = "error", e.code
        result = {"ok": False, "tool": name, "error": {"code": e.code, "message": str(e), **e.extra}}
    except Exception as e:  # noqa: BLE001
        status, code = "error", "INTERNAL"
        result = {"ok": False, "tool": name, "error": {"code": "INTERNAL", "message": type(e).__name__}}
    ms = int((time.time() - t0) * 1000)
    try:
        safe_args = {k: v for k, v in args.items() if k not in ("password", "contact_phone", "shown_phone")}
        conn.execute(
            "INSERT INTO tool_executions(id, conversation_id, turn_id, tool, args_json, authz_decision, status, error_code, duration_ms, created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (dbm.new_id(), conversation_id, turn_id, name, json.dumps(safe_args, ensure_ascii=False, default=str), decision, status, code, ms, clock.iso()))
    except sqlite3.Error:
        pass
    result["ms"] = ms
    return result
