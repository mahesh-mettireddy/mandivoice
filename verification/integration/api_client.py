"""Isolated C11 HTTP API client with per-user cookie jars, CSRF handling, and strict transport checks."""

from __future__ import annotations

import http.cookiejar
import json
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import urlparse

from verification.integration.config import (
    LOCAL_HOSTS,
    BlockedExternalDependency,
    HarnessConfigError,
    TargetConfig,
)

FORBIDDEN_TARGET_ENVS = frozenset({"prod", "production", "staging", "live"})
ALLOWED_DISPOSABLE_ENVS = frozenset({"test", "disposable", "local", "sandbox", "ci", "dev_disposable"})
SAFE_READONLY_METHODS = frozenset({"GET", "HEAD"})
MUTATING_HTTP_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})
ALLOWED_HTTP_METHODS = SAFE_READONLY_METHODS | MUTATING_HTTP_METHODS


def _origin_tuple(url: str) -> tuple[str, str, int]:
    """Extract normalized (scheme, host, effective_port) tuple for strict full-origin comparison."""
    p = urlparse(url)
    scheme = (p.scheme or "").casefold()
    host = (p.hostname or "").casefold()
    if p.port is not None:
        port = p.port
    elif scheme == "https":
        port = 443
    elif scheme == "http":
        port = 80
    else:
        port = 0
    return (scheme, host, port)


@dataclass(frozen=True)
class ApiResponse:
    status: int
    headers: dict[str, str]
    body_text: str
    json_data: Any | None = None


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Fail closed on HTTP redirects unless explicitly same-origin/disposable and allowed."""

    def __init__(self, config: TargetConfig) -> None:
        super().__init__()
        self.config = config

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ARG002
        base_url = self.config.base_url or req.full_url
        base_scheme, base_host, base_port = _origin_tuple(base_url)
        tgt_scheme, tgt_host, tgt_port = _origin_tuple(newurl)

        if base_scheme == "https" and tgt_scheme != "https":
            raise HarnessConfigError(
                f"Blocked HTTPS->HTTP scheme downgrade redirect ({code}) from {base_url!r} to {newurl!r}"
            )
        if (tgt_scheme, tgt_host, tgt_port) != (base_scheme, base_host, base_port):
            raise HarnessConfigError(
                f"Blocked cross-origin/port HTTP {code} redirect to {(tgt_scheme, tgt_host, tgt_port)!r} (expected {(base_scheme, base_host, base_port)!r})"
            )
        if tgt_host not in LOCAL_HOSTS and not (
            self.config.allow_remote_disposable and self.config.disposable_env_confirmed
        ):
            raise HarnessConfigError(f"Blocked HTTP {code} redirect to non-local host: {tgt_host!r}")
        if not self.config.allow_http_redirects:
            raise BlockedExternalDependency(
                "HTTP_REDIRECT_BLOCKED",
                f"API endpoint returned unexpected HTTP {code} redirect to {newurl!r} (allow_http_redirects=False).",
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UserSessionClient:
    """Independent user HTTP session with isolated cookies, CSRF header, and retry controls."""

    def __init__(self, config: TargetConfig, label: str = "anon") -> None:
        self.config = config
        self.label = label
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookie_jar),
            _SafeRedirectHandler(config),
        )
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
        upper_method = method.strip().upper()
        if upper_method not in ALLOWED_HTTP_METHODS:
            raise HarnessConfigError(
                f"Unsupported HTTP method {method!r}; allowed methods: {sorted(ALLOWED_HTTP_METHODS)}"
            )
        if upper_method in MUTATING_HTTP_METHODS:
            # Transport-level fail-closed enforcement: mutations require disposable + allow_mutation_tests=True
            self.config.require_mutation_allowed()

        url = f"{self._base()}{path}"
        req_headers: dict[str, str] = {"Accept": "application/json"}
        if headers:
            req_headers.update({str(k): str(v) for k, v in headers.items()})
        if upper_method in MUTATING_HTTP_METHODS:
            base = urlparse(self._base())
            req_headers.setdefault("Origin", f"{base.scheme}://{base.netloc}")
        if include_csrf and upper_method in ("POST", "PATCH", "PUT", "DELETE") and self.csrf_token:
            req_headers.setdefault("X-CSRF-Token", self.csrf_token)
        if idempotency_key:
            req_headers["Idempotency-Key"] = idempotency_key

        data_bytes: bytes | None = None
        if json_body is not None:
            data_bytes = json.dumps(json_body, allow_nan=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        attempts = (self.config.max_get_retries + 1) if (upper_method == "GET" and retry_transient_get) else 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=upper_method)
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
                raise BlockedExternalDependency("C1_API_UNREACHABLE", f"{upper_method} {url} failed: {exc.reason}") from exc

        raise BlockedExternalDependency("C1_API_UNREACHABLE", f"{upper_method} {url} failed: {last_exc}")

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
        elif isinstance(parsed, Mapping) and isinstance(parsed.get("csrf"), str) and parsed.get("user_id"):
            self.csrf_token = parsed["csrf"]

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
        """Require positive MandiVoice service identity, disposable env marker, and expected revision."""
        live = self.request("GET", "/api/v1/health/live")
        if live.status != 200 or not isinstance(live.json_data, Mapping):
            raise BlockedExternalDependency(
                "C1_UNHEALTHY",
                f"/api/v1/health/live returned HTTP {live.status} with non-JSON or missing payload",
            )
        payload = live.json_data

        svc = payload.get("service") or payload.get("app")
        if not svc or not str(svc).strip():
            raise BlockedExternalDependency(
                "TARGET_IDENTITY_MISSING",
                "Target /api/v1/health/live omitted 'service'/'app' identity (bind service='mandivoice' or harness identity endpoint before running live tests).",
            )
        if self.config.expected_service and str(svc).strip().casefold() != self.config.expected_service.strip().casefold():
            raise BlockedExternalDependency(
                "TARGET_SERVICE_MISMATCH",
                f"Target service {svc!r} != expected {self.config.expected_service!r}",
            )

        env_val = payload.get("environment") or payload.get("app_env")
        is_disposable_flag = payload.get("disposable") is True
        if env_val is not None and str(env_val).strip().casefold() in FORBIDDEN_TARGET_ENVS:
            raise HarnessConfigError(
                f"Refusing non-disposable target environment reported by target: {env_val!r}"
            )
        env_ok = (env_val is not None and str(env_val).strip().casefold() in ALLOWED_DISPOSABLE_ENVS) or is_disposable_flag
        if not env_ok:
            raise BlockedExternalDependency(
                "DISPOSABLE_EVIDENCE_MISSING",
                f"Target /api/v1/health/live lacks positive disposable-environment evidence (environment={env_val!r}, disposable={payload.get('disposable')!r}).",
            )

        if self.config.expected_revision:
            rev = payload.get("revision") or payload.get("version")
            if not rev or not str(rev).strip():
                raise BlockedExternalDependency(
                    "TARGET_REVISION_MISSING",
                    f"Target /api/v1/health/live did not report revision (expected {self.config.expected_revision!r})",
                )
            if str(rev).strip() != self.config.expected_revision.strip():
                raise BlockedExternalDependency(
                    "REVISION_MISMATCH",
                    f"Target revision {rev!r} != expected {self.config.expected_revision!r}",
                )
        return dict(payload)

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
        return self.request(
            "POST",
            "/api/v1/auth/login",
            json_body={"username": username, "password": password},
        )

    def logout(self) -> ApiResponse:
        return self.request("POST", "/api/v1/auth/logout")

    def me(self) -> ApiResponse:
        return self.request("GET", "/api/v1/me")

    def localities(self, pin: str) -> ApiResponse:
        return self.request("GET", f"/api/v1/localities?pin={pin}")

    def capabilities(self) -> ApiResponse:
        return self.request("GET", "/api/v1/capabilities")

    def openapi_schema(self) -> ApiResponse:
        return self.request("GET", "/api/openapi.json")

    def decide_proposal(
        self,
        proposal_id: str,
        *,
        decision: str,
        expected_hash: str,
        idempotency_key: str | None = None,
    ) -> ApiResponse:
        return self.request(
            "POST",
            f"/api/v1/proposals/{proposal_id}/decision",
            json_body={"decision": decision, "expected_hash": expected_hash},
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )

    def action_status(self, key: str) -> ApiResponse:
        return self.request("GET", f"/api/v1/actions/{key}")
