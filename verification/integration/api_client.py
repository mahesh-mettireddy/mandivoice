"""Isolated C11 HTTP API client with per-user cookie jars, CSRF handling, and strict response checks."""

from __future__ import annotations

import http.cookiejar
import json
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping

from verification.integration.config import BlockedExternalDependency, TargetConfig


@dataclass(frozen=True)
class ApiResponse:
    status: int
    headers: dict[str, str]
    body_text: str
    json_data: Any | None = None


class UserSessionClient:
    """Independent user HTTP session with isolated cookies, CSRF header, and retry controls."""

    def __init__(self, config: TargetConfig, label: str = "anon") -> None:
        self.config = config
        self.label = label
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        self.csrf_token: str | None = None

    def _base(self) -> str:
        return self.config.require_api_target()

    def clear_local_session(self) -> None:
        self.cookie_jar.clear()
        self.csrf_token = None

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        idempotency_key: str | None = None,
        include_csrf: bool = True,
        retry_transient_get: bool = True,
    ) -> ApiResponse:
        url = f"{self._base()}{path}"
        req_headers: dict[str, str] = {"Accept": "application/json"}
        if headers:
            req_headers.update({str(k): str(v) for k, v in headers.items()})
        if include_csrf and method.upper() in ("POST", "PATCH", "PUT", "DELETE") and self.csrf_token:
            req_headers.setdefault("X-CSRF-Token", self.csrf_token)
        if idempotency_key:
            req_headers["Idempotency-Key"] = idempotency_key

        data_bytes: bytes | None = None
        if json_body is not None:
            data_bytes = json.dumps(json_body, allow_nan=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        attempts = (self.config.max_get_retries + 1) if (method.upper() == "GET" and retry_transient_get) else 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method.upper())
            try:
                with self.opener.open(req, timeout=self.config.request_timeout_s) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    hdrs = {k.casefold(): v for k, v in resp.headers.items()}
                    self._capture_csrf(hdrs, raw)
                    parsed = self._try_parse_json(raw)
                    return ApiResponse(status=int(resp.status), headers=hdrs, body_text=raw, json_data=parsed)
            except urllib.error.HTTPError as err:
                raw = err.read().decode("utf-8", errors="replace") if err.fp else ""
                hdrs = {k.casefold(): v for k, v in err.headers.items()} if err.headers else {}
                parsed = self._try_parse_json(raw)
                if err.code == 503 and attempt + 1 < attempts:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                return ApiResponse(status=int(err.code), headers=hdrs, body_text=raw, json_data=parsed)
            except urllib.error.URLError as exc:
                last_exc = exc
                if attempt + 1 < attempts:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                raise BlockedExternalDependency("C1_API_UNREACHABLE", f"{method} {url} failed: {exc.reason}") from exc

        raise BlockedExternalDependency("C1_API_UNREACHABLE", f"{method} {url} failed: {last_exc}")

    def _capture_csrf(self, headers: Mapping[str, str], body_text: str) -> None:
        if "x-csrf-token" in headers:
            self.csrf_token = headers["x-csrf-token"]
            return
        for c in self.cookie_jar:
            if "csrf" in c.name.casefold() and c.value:
                self.csrf_token = c.value
                return
        parsed = self._try_parse_json(body_text)
        if isinstance(parsed, Mapping) and isinstance(parsed.get("csrf_token"), str):
            self.csrf_token = parsed["csrf_token"]

    @staticmethod
    def _try_parse_json(raw: str) -> Any | None:
        if not raw.strip():
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    # --- Typed C11 /api/v1 endpoints ---

    def verify_target_identity(self) -> dict[str, Any]:
        live = self.request("GET", "/api/v1/health/live")
        if live.status != 200:
            raise BlockedExternalDependency("C1_UNHEALTHY", f"/api/v1/health/live returned HTTP {live.status}")
        if self.config.expected_revision and isinstance(live.json_data, Mapping):
            rev = live.json_data.get("revision") or live.json_data.get("version")
            if rev and str(rev).strip() != self.config.expected_revision.strip():
                raise BlockedExternalDependency(
                    "REVISION_MISMATCH",
                    f"Target revision {rev!r} != expected {self.config.expected_revision!r}",
                )
        return dict(live.json_data) if isinstance(live.json_data, Mapping) else {"status": live.status}

    def register(
        self,
        *,
        username: str,
        password: str,
        role: str,
        display_name: str,
        language: str,
        locality_id: str,
    ) -> ApiResponse:
        self.config.require_mutation_allowed()
        return self.request(
            "POST",
            "/api/v1/auth/register",
            json_body={
                "username": username,
                "password": password,
                "role": role,
                "display_name": display_name,
                "language": language,
                "locality_id": locality_id,
            },
        )

    def login(self, *, username: str, password: str) -> ApiResponse:
        self.config.require_mutation_allowed()
        return self.request(
            "POST",
            "/api/v1/auth/login",
            json_body={"username": username, "password": password},
        )

    def logout(self) -> ApiResponse:
        self.config.require_mutation_allowed()
        res = self.request("POST", "/api/v1/auth/logout")
        return res

    def me(self) -> ApiResponse:
        return self.request("GET", "/api/v1/me")

    def localities(self, pin: str) -> ApiResponse:
        return self.request("GET", f"/api/v1/localities?pin={pin}")

    def capabilities(self) -> ApiResponse:
        return self.request("GET", "/api/v1/capabilities")

    def openapi_schema(self) -> ApiResponse:
        return self.request("GET", "/openapi.json")

    def decide_proposal(
        self,
        proposal_id: str,
        *,
        decision: str,
        expected_hash: str,
        idempotency_key: str | None = None,
    ) -> ApiResponse:
        self.config.require_mutation_allowed()
        return self.request(
            "POST",
            f"/api/v1/proposals/{proposal_id}/decision",
            json_body={"decision": decision, "expected_hash": expected_hash},
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )

    def action_status(self, key: str) -> ApiResponse:
        return self.request("GET", f"/api/v1/actions/{key}")
