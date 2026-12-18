"""Self-hosted AI provider configuration, BYOK Gemini transport, and quota guards."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
from collections import deque
from dataclasses import dataclass
from time import monotonic
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from intelligence.contracts import ProviderError
from intelligence.gateway import Gateway

LOG = logging.getLogger(__name__)
DEFAULT_GEMINI_TEXT_MODEL = "gemini-2.5-flash-lite"
DEFAULT_GEMINI_LIVE_MODEL = "gemini-2.5-flash-native-audio-preview-12-2025"
DEFAULT_OLLAMA_BASE_URL = "http://host.docker.internal:11434"
_TRUTHY = frozenset({"1", "true", "yes", "on"})
_MODEL_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{1,80}")

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[UUID, deque[float]] = {}


def _flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in _TRUTHY


def _bounded_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        val = int(os.getenv(name, str(default)).strip())
    except ValueError:
        return default
    return max(lo, min(hi, val))


def allow_paid_providers() -> bool:
    return _flag("ALLOW_PAID_PROVIDERS", False)


def market_live_enabled() -> bool:
    return _flag("MARKET_LIVE", False)


def voice_session_max_minutes() -> int:
    return _bounded_int("VOICE_SESSION_MAX_MINUTES", 10, 1, 30)


def voice_session_max_seconds() -> int:
    return voice_session_max_minutes() * 60


def max_output_tokens() -> int:
    return _bounded_int("MAX_OUTPUT_TOKENS", 1024, 128, 4096)


def check_ai_rate_limit(actor_id: UUID) -> bool:
    """Sliding 60s per-actor cap preventing runaway quota drain."""
    limit = _bounded_int("MAX_AI_REQUESTS_PER_MINUTE", 30, 1, 120)
    now = monotonic()
    cutoff = now - 60.0
    with _RATE_LOCK:
        if len(_RATE_BUCKETS) > 1024:
            stale = [k for k, q in _RATE_BUCKETS.items() if not q or q[-1] < cutoff]
            for k in stale[:256]:
                _RATE_BUCKETS.pop(k, None)
        bucket = _RATE_BUCKETS.setdefault(actor_id, deque())
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


def reset_rate_limits() -> None:
    """Test helper only."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def _safe_ollama_url(raw: str) -> str | None:
    parsed = urlsplit((raw or "").strip().rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None
    return parsed.geturl().rstrip("/")


def resolved_provider() -> str:
    raw = os.getenv("AI_PROVIDER", "").strip().lower()
    if raw in {"offline", "gemini", "ollama", "vertex"}:
        return raw
    if os.getenv("LLM_PROVIDER", "").strip().lower() == "google":
        return "vertex"
    return "offline"


@dataclass(frozen=True)
class ProviderStatus:
    provider: str = "offline"
    mode: str = "OFFLINE_DEMO"
    status: str = "READY"
    simulated: bool = True
    text_model: str | None = None
    live_model: str | None = None
    notice: str = "Offline deterministic demo mode. No external AI calls are made."


@dataclass(frozen=True)
class GeminiAPIKeyTransport:
    """Gemini Developer API HTTPS transport using x-goog-api-key header (never URL query)."""

    api_key: str

    async def post(self, url: str, body: dict[str, Any], deadline: float) -> dict[str, Any]:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ProviderError("TIMEOUT")
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        try:
            async with asyncio.timeout(remaining):
                async with httpx.AsyncClient(follow_redirects=False, timeout=min(remaining, 12.0)) as client:
                    response = await client.post(url, headers=headers, json=body)
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise ProviderError("TIMEOUT") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("UNAVAILABLE") from exc

        if response.status_code in {401, 403}:
            raise ProviderError("INVALID_KEY")
        if response.status_code == 404:
            raise ProviderError("MODEL_UNAVAILABLE")
        if response.status_code == 429:
            body_text = ""
            try:
                body_text = response.text.lower()
            except ValueError:
                body_text = ""
            if "quota" in body_text or "exceeded" in body_text:
                raise ProviderError("QUOTA_EXHAUSTED")
            raise ProviderError("RATE_LIMIT")
        if response.status_code == 400:
            raise ProviderError("INVALID_INPUT")
        if not response.is_success:
            raise ProviderError("UNAVAILABLE")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError("INVALID_SCHEMA") from exc
        if not isinstance(payload, dict):
            raise ProviderError("INVALID_SCHEMA")
        return payload


def configure_ai_providers(gateway: Gateway) -> ProviderStatus:
    """Configure gateway exclusively for the selected mode with zero paid fallback."""
    gateway.models = ()
    gateway.agent = None
    mode = resolved_provider()

    if mode == "offline":
        return ProviderStatus()

    if mode == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            LOG.warning("AI_PROVIDER=gemini requested without GEMINI_API_KEY; staying in offline mode")
            return ProviderStatus(
                provider="offline",
                mode="OFFLINE_DEMO",
                status="MISSING_KEY",
                simulated=True,
                notice="GEMINI_API_KEY is not configured. Running in offline deterministic demo mode.",
            )
        text_model = os.getenv("GEMINI_TEXT_MODEL", DEFAULT_GEMINI_TEXT_MODEL).strip() or DEFAULT_GEMINI_TEXT_MODEL
        live_model = os.getenv("GEMINI_LIVE_MODEL", DEFAULT_GEMINI_LIVE_MODEL).strip() or DEFAULT_GEMINI_LIVE_MODEL
        if not _MODEL_RE.fullmatch(text_model):
            LOG.warning("Invalid GEMINI_TEXT_MODEL configured; staying in offline mode")
            return ProviderStatus(
                provider="offline",
                mode="OFFLINE_DEMO",
                status="MODEL_UNAVAILABLE",
                simulated=True,
                notice="Configured Gemini text model identifier is invalid. Running in offline mode.",
            )
        from adapters.google_agent import GoogleAgent

        transport = GeminiAPIKeyTransport(api_key=api_key)
        gateway.agent = GoogleAgent(
            project="",
            location="",
            model=text_model,
            transport=transport,
            api_mode="developer_api",
            max_output_tokens=max_output_tokens(),
        )
        live_ok = bool(_MODEL_RE.fullmatch(live_model))
        return ProviderStatus(
            provider="gemini",
            mode="GEMINI_BYOK",
            status="READY",
            simulated=False,
            text_model=text_model,
            live_model=live_model if live_ok else None,
            notice=(
                "Gemini Developer API (BYOK) active. Billing tier depends on your own Google AI Studio project; "
                "no paid fallback is enabled."
            ),
        )

    if mode == "ollama":
        ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
        base_url = _safe_ollama_url(os.getenv("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE_URL))
        if not ollama_model or not base_url:
            LOG.warning("AI_PROVIDER=ollama requires OLLAMA_MODEL and valid OLLAMA_BASE_URL; staying in offline mode")
            return ProviderStatus(
                provider="offline",
                mode="OFFLINE_DEMO",
                status="MODEL_UNAVAILABLE",
                simulated=True,
                notice="Ollama model or base URL is missing/invalid. Running in offline deterministic demo mode.",
            )
        from adapters.ollama_agent import OllamaAgent

        gateway.agent = OllamaAgent(
            base_url=base_url,
            model=ollama_model,
            max_output_tokens=max_output_tokens(),
        )
        return ProviderStatus(
            provider="ollama",
            mode="OLLAMA_LOCAL",
            status="READY",
            simulated=False,
            text_model=ollama_model,
            live_model=None,
            notice="Local Ollama inference active (text mode). Live multilingual voice requires Gemini Live BYOK.",
        )

    # Legacy Vertex AI path is strictly blocked unless explicitly allowed.
    if not allow_paid_providers():
        LOG.warning("Vertex AI disabled because ALLOW_PAID_PROVIDERS is false; running offline")
        return ProviderStatus(
            provider="offline",
            mode="OFFLINE_DEMO",
            status="PAID_DISABLED",
            simulated=True,
            notice="Managed Vertex AI provider disabled (ALLOW_PAID_PROVIDERS=false). Running in offline mode.",
        )
    from adapters.google_gemini import configure_gemini

    configure_gemini(gateway)
    active = bool(gateway.models or gateway.agent)
    return ProviderStatus(
        provider="vertex" if active else "offline",
        mode="VERTEX_LEGACY" if active else "OFFLINE_DEMO",
        status="READY" if active else "UNAVAILABLE",
        simulated=not active,
        text_model=os.getenv("LLM_MODEL") if active else None,
        live_model=os.getenv("WISHU_LIVE_MODEL") if active and os.getenv("WISHU_LIVE") == "1" else None,
        notice="Legacy Vertex AI mode enabled explicitly via ALLOW_PAID_PROVIDERS=true." if active else "Vertex AI not configured.",
    )
