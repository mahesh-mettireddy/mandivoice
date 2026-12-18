"""Unit tests for self-hosted AI provider abstraction, BYOK Gemini, Ollama, and quota guards."""

from __future__ import annotations

from time import monotonic
from typing import Any, Self
from uuid import uuid4

import httpx
import pytest
from adapters import ai_provider, wishu_live
from adapters.google_agent import GoogleAgent
from adapters.ollama_agent import OllamaAgent, _ollama_tools
from intelligence.contracts import ProviderError
from intelligence.gateway import Gateway


def test_offline_default_makes_no_external_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("AI_PROVIDER", "LLM_PROVIDER", "GEMINI_API_KEY", "OLLAMA_MODEL", "WISHU_LIVE", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(key, raising=False)
    gw = Gateway()
    status = ai_provider.configure_ai_providers(gw)
    assert status.provider == "offline"
    assert status.mode == "OFFLINE_DEMO"
    assert status.simulated is True
    assert not gw.models and gw.agent is None
    assert wishu_live.enabled() is False


def test_gemini_missing_key_falls_back_to_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    gw = Gateway()
    status = ai_provider.configure_ai_providers(gw)
    assert status.provider == "offline"
    assert status.status == "MISSING_KEY"
    assert status.simulated is True
    assert gw.agent is None
    assert wishu_live.enabled() is False


def test_gemini_byok_configures_developer_api_without_gcp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-byok-key-for-unit-test")
    monkeypatch.setenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash-lite")
    monkeypatch.setenv("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    gw = Gateway()
    status = ai_provider.configure_ai_providers(gw)
    assert status.provider == "gemini"
    assert status.mode == "GEMINI_BYOK"
    assert status.simulated is False
    assert isinstance(gw.agent, GoogleAgent)
    assert gw.agent.api_mode == "developer_api"
    assert gw.agent.model == "gemini-2.5-flash-lite"
    assert wishu_live.enabled() is True


def test_vertex_blocked_when_paid_providers_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "vertex")
    monkeypatch.setenv("ALLOW_PAID_PROVIDERS", "false")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "mandivoice")
    monkeypatch.setenv("WISHU_LIVE", "1")
    gw = Gateway()
    status = ai_provider.configure_ai_providers(gw)
    assert status.provider == "offline"
    assert status.status == "PAID_DISABLED"
    assert gw.agent is None and not gw.models
    assert wishu_live.enabled() is False


def test_ollama_configuration_and_tool_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:7b")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    gw = Gateway()
    status = ai_provider.configure_ai_providers(gw)
    assert status.provider == "ollama"
    assert status.mode == "OLLAMA_LOCAL"
    assert isinstance(gw.agent, OllamaAgent)
    assert wishu_live.enabled() is False
    tools = _ollama_tools("SELLER")
    assert any(t["function"]["name"] == "save_produce_draft" for t in tools)
    assert not any(t["function"]["name"] in {"approve", "commit_agreement"} for t in tools)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("http_status", "body", "expected"),
    [
        (401, {"error": {"message": "bad key"}}, "INVALID_KEY"),
        (403, {"error": {"message": "forbidden"}}, "INVALID_KEY"),
        (404, {"error": {"message": "model not found"}}, "MODEL_UNAVAILABLE"),
        (429, {"error": {"message": "Quota exceeded"}}, "QUOTA_EXHAUSTED"),
        (429, {"error": {"message": "Slow down"}}, "RATE_LIMIT"),
    ],
)
async def test_gemini_transport_error_classification_and_header_auth(
    monkeypatch: pytest.MonkeyPatch, http_status: int, body: dict[str, Any], expected: str
) -> None:
    captured: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, **_: Any) -> None:
            pass

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

        async def post(self, url: str, headers: dict[str, str], json: dict[str, Any]) -> httpx.Response:
            captured["url"] = url
            captured["headers"] = headers
            return httpx.Response(http_status, json=body)

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    transport = ai_provider.GeminiAPIKeyTransport(api_key="secret-test-key-xyz")
    with pytest.raises(ProviderError, match=expected):
        await transport.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent",
            {"contents": []},
            monotonic() + 5,
        )
    # API key must travel in header only, never in URL query string.
    assert "secret-test-key-xyz" not in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == "secret-test-key-xyz"


def test_flags_limits_and_rate_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MARKET_LIVE", "false")
    assert ai_provider.market_live_enabled() is False
    monkeypatch.setenv("MARKET_LIVE", "true")
    assert ai_provider.market_live_enabled() is True
    monkeypatch.setenv("MARKET_LIVE", "0")
    assert ai_provider.market_live_enabled() is False
    monkeypatch.setenv("VOICE_SESSION_MAX_MINUTES", "99")
    assert ai_provider.voice_session_max_seconds() == 1800
    monkeypatch.setenv("MAX_AI_REQUESTS_PER_MINUTE", "2")
    ai_provider.reset_rate_limits()
    actor = uuid4()
    assert ai_provider.check_ai_rate_limit(actor) is True
    assert ai_provider.check_ai_rate_limit(actor) is True
    assert ai_provider.check_ai_rate_limit(actor) is False
    ai_provider.reset_rate_limits()
