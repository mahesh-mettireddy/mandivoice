"""Gemini request/response contract with synthetic results and no network."""

from time import monotonic
from typing import Any

import pytest

from adapters.google_gemini import GoogleGemini
from intelligence.contracts import ModelInterpretation, ModelRequest, ProviderError, Target
from intelligence.numbers import mentions, validate_interpretation


class Stub:
    def __init__(self, response: dict[str, Any]):
        self.response = response
        self.last: tuple[str, dict[str, Any]] | None = None

    async def post(self, url: str, body: dict[str, Any], deadline: float) -> dict[str, Any]:
        self.last = (url, body)
        return self.response


REQUEST = ModelRequest(
    role="SELLER",
    allowed_tools=["own_stock"],
    locale="en",
    transcript="Show my produce",
    target=Target(kind="NONE"),
)
ANSWER = ModelInterpretation(
    intent="INFORMATION", target=REQUEST.target, requested_tool="own_stock", patches=[], ambiguity=None
)


@pytest.mark.asyncio
async def test_structured_request_does_not_send_unverified_thinking_settings() -> None:
    transport = Stub(
        {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": ANSWER.model_dump_json()}]}}]}
    )
    model = GoogleGemini("test-project", "global", "gemini-test-model", transport)
    result = await model.interpret(REQUEST, monotonic() + 2)
    validate_interpretation(REQUEST, result, mentions(REQUEST.transcript))
    assert result == ANSWER
    assert transport.last is not None
    endpoint, request = transport.last
    assert endpoint.startswith("https://aiplatform.googleapis.com/v1/projects/test-project")
    generation = request["generationConfig"]
    assert generation["responseMimeType"] == "application/json"
    assert generation["responseJsonSchema"] == ModelInterpretation.model_json_schema()
    assert "thinkingConfig" not in generation


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "REFUSAL"),
        ({"candidates": [{"finishReason": "SAFETY"}]}, "REFUSAL"),
        ({"candidates": [{"finishReason": "MAX_TOKENS"}]}, "INVALID_SCHEMA"),
        (
            {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not JSON"}]}}]},
            "INVALID_SCHEMA",
        ),
    ],
)
async def test_refused_incomplete_or_invalid_responses_fail_closed(
    response: dict[str, Any], expected: str
) -> None:
    with pytest.raises(ProviderError, match=expected):
        await GoogleGemini("test-project", "global", "gemini-test-model", Stub(response)).interpret(
            REQUEST, monotonic() + 2
        )
