"""C09/10 on the local application. All Google transports here are synthetic."""

from __future__ import annotations

import io
import json
from time import monotonic
from unittest.mock import patch
from uuid import uuid4
import wave

from . import wishu_provider_suite as check
from .config import BlockedExternalDependency
from .live_commerce import Trade, expect, local_app
from .live_identity import observation


def request(text):
    return dict(client_turn_id=str(uuid4()), modality="TEXT", text=text)


def turn(c, text):
    response = c.post("wishu/turn", json=request(text))
    expect(response.status_code == 200, "Text turn failed")
    return response.json()


def pcm(seconds):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "uncompressed"))
        f.writeframes(b"\x01\x00" * 16000 * seconds)
    return buf.getvalue()


def contracts(t, c, g):
    from pydantic import ValidationError
    from adapters.google_speech import GoogleSTT
    from intelligence.contracts import ModelInterpretation

    class Transport:
        calls = 0

        async def post(self, url, body, deadline):
            self.calls += 1
            expect(body.get("content"), "No derivative audio provided")
            return {"results": [{"alternatives": [{"transcript": "my earnings"}]}]}

    def upload(data, fields=None, mime="audio/wav"):
        return c.post(
            "wishu/turn",
            data=dict(modality="AUDIO", client_turn_id=str(uuid4()), **(fields or {})),
            files={"audio": ("sample.wav", data, mime)},
        )

    valid = request("x" * 4000)
    check.validate_turn_request_contract(valid)
    expect(
        c.post("wishu/turn", json=valid).status_code == 200,
        "Exact text boundary unavailable",
    )
    rejects = [
        c.post("wishu/turn", json=request("x" * 4001)),
        c.post(
            "wishu/turn", json=dict(request("hi"), audio_url="https://example.invalid")
        ),
        c.post(
            "wishu/turn", json={"modality": "AUDIO", "client_turn_id": str(uuid4())}
        ),
        upload(pcm(1), dict(text="my offers")),
        upload(pcm(1), mime="text/plain"),
        upload(b"x" * (5 * 1024 * 1024 + 1)),
    ]
    statuses = [r.status_code for r in rejects]
    expect(
        statuses == [422, 422, 422, 422, 422, 413], "XOR, MIME or upload limit failed"
    )
    tr = Transport()
    clip = pcm(30)
    check.validate_turn_request_contract(
        dict(
            modality="AUDIO",
            audio_bytes=clip,
            mime_type="audio/wav",
            audio_duration_s=30,
            audio_size_bytes=len(clip),
        )
    )
    with patch.object(
        g,
        "listeners",
        (GoogleSTT("test-project", "global", "synthetic", frozenset({"en"}), tr),),
    ):
        allowed = upload(clip)
        too_long = upload(pcm(31))
    expect(
        allowed.json().get("transcript") == "my earnings"
        and tr.calls == 1
        and too_long.json().get("error_code") == "INVALID_INPUT",
        "Audio duration boundary failed",
    )
    from adapters import wishu_http
    from adapters.google_gemini import GoogleGemini

    transport = SyntheticTransport("OK")
    adapter = GoogleGemini("test-project", "global", "synthetic-no-thinking", transport)
    with (
        patch.object(g, "models", (adapter,)),
        patch.object(wishu_http, "execute", wraps=wishu_http.execute) as dispatch,
    ):
        answer = turn(c, "my earnings")
        tools = [call.args[-1].requested_tool for call in dispatch.call_args_list]
    expect(
        tools == ["earnings"] and answer["outcome"] == "INFORMATION",
        "Unexpected dispatch or tool chain",
    )
    model = dict(
        intent="INFORMATION",
        target={"kind": "NONE"},
        patches=[],
        requested_tool="earnings",
        ambiguity=None,
    )
    parsed = ModelInterpretation.model_validate(model)
    check.validate_model_interpretation_contract(
        parsed.model_dump(mode="json"), tools_called_this_turn=tools
    )
    for change in [
        dict(commit=True),
        dict(extra_key="x"),
        dict(requested_tool="approve"),
        dict(requested_tool=["own_stock"] * 4),
        dict(target={"kind": "NONE", "role": "ADMIN"}),
    ]:
        try:
            ModelInterpretation.model_validate({**model, **change})
        except ValidationError:
            continue
        raise AssertionError("Model accepted extra authority or multiple tool dispatch")
    return observation(
        "invalid_modalities_and_sizes",
        [422] * 5 + [413],
        statuses,
        statuses + [allowed.status_code, too_long.status_code],
    )


class SyntheticTransport:
    """Simulate responses below the real Gemini adapter, with no network."""

    def __init__(self, mode):
        self.mode = mode
        self.calls = 0
        self.config = {}

    async def post(self, url, body, deadline):
        from intelligence.contracts import ProviderError

        self.calls += 1
        self.config = body["generationConfig"]
        expect(
            self.config.get("responseJsonSchema") and 0 < deadline - monotonic() <= 12,
            "Unbounded model request",
        )
        if self.mode == "REFUSAL":
            return {"promptFeedback": {"blockReason": "SAFETY"}}
        if self.mode == "INVALID_SCHEMA":
            return {"candidates": []}
        if self.mode not in {"OK", "AMBIGUOUS"}:
            raise ProviderError(self.mode)
        data = dict(
            intent="INFORMATION",
            target={"kind": "NONE"},
            patches=[],
            requested_tool="earnings",
            ambiguity=None,
        )
        if self.mode == "AMBIGUOUS":
            data.update(
                intent="CLARIFY",
                requested_tool=None,
                ambiguity=dict(field="amount", reason="not clear"),
            )
        return {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {"parts": [{"text": json.dumps(data)}]},
                }
            ]
        }


def resilience(t, c, g):
    from adapters.google_gemini import GoogleGemini
    from intelligence.contracts import ProviderError

    def model(transport):
        return GoogleGemini(
            "test-project", "global", "synthetic-no-thinking", transport
        )

    class Offline:
        voices = {"en": "synthetic"}

        async def synthesize(self, speech, locale, deadline):
            expect(bool(speech.text), "No written answer")
            raise ProviderError("UNAVAILABLE")

    ready = c.get("health/ready").status_code
    expect(
        c.get("health/live").status_code == 200 and ready == 200,
        "Optional services broke core health",
    )
    with patch.object(g, "speaker", Offline()):
        written = turn(c, "my earnings")
        path = "wishu/turns/" + written["client_turn_id"]
        failure = c.post(path + "/speech")
        after = c.get(path).json()
    expect(
        failure.status_code == 503 and after == dict(written, speech_status="FAILED"),
        "TTS failure lost canonical result",
    )
    counts = {}
    for code in sorted(check.ALLOWED_PROVIDER_ERRORS | {"AMBIGUOUS"}):
        main = SyntheticTransport(code)
        backup = SyntheticTransport("OK")
        with (
            patch.object(g, "models", (model(main), model(backup))),
            patch.object(g, "cooldown_until", {}),
        ):
            started = monotonic()
            reply = turn(c, "my earnings")
            elapsed = (monotonic() - started) * 1000
        counts[code] = main.calls + backup.calls
        expect(main.calls == 1 and elapsed < 20000, "Unbounded request")
        if code == "AMBIGUOUS":
            expect(
                backup.calls == 0 and reply["outcome"] == "CLARIFICATION",
                "Ambiguity bypassed",
            )
            continue
        if code in check.RETRYABLE_PROVIDER_ERRORS:
            expect(
                backup.calls == 1 and reply["outcome"] == "INFORMATION",
                "Technical fallback failed",
            )
        else:
            expect(
                backup.calls == 0 and reply["error_code"] == code,
                "Permanent failure retried",
            )
        check.assert_provider_resilience_contract(
            provider_config=dict(
                max_attempts=g.attempts,
                turn_deadline_s=g.turn_seconds,
                llm_deadline_s=g.model_seconds,
                llm_provider="google",
                thinking_supported=False,
                thinking_level=main.config.get("thinkingConfig"),
            ),
            error_category=code,
            attempts_made=counts[code],
            latency_ms=elapsed,
            fallback_invoked_on_refusal_or_ambiguity=bool(backup.calls)
            and code not in check.RETRYABLE_PROVIDER_ERRORS,
            tts_failure_turn_result=dict(
                speech_status=after["speech_status"], canonical_text=after["text"]
            ),
            health_ready_status_when_ai_disabled=ready,
        )
    expect(t.stock(t.lot) == t.before, "Provider probes mutated commercial state")
    return observation(
        "synthetic_attempts",
        dict(
            AMBIGUOUS=1,
            REFUSAL=1,
            INVALID_INPUT=1,
            TIMEOUT=2,
            UNAVAILABLE=2,
            RATE_LIMIT=2,
            INVALID_SCHEMA=2,
        ),
        counts,
        [ready, failure.status_code],
    )


def lifecycle(t, c, g):
    """Measure actual local elapsed time, with no provider latency implied."""
    started = monotonic()
    outcomes = []

    def say(text):
        result = turn(c, text)
        outcomes.append(result["outcome"])
        return result

    def drafts():
        return t.one(
            "SELECT count(*) AS n FROM produce_drafts WHERE seller_id=%s",
            t.s["user_id"],
        )["n"]

    def current():
        return c.get("wishu/tasks").json()

    start = drafts()
    partial = say("Sell Tomato 25 kg")
    fields = partial["cards"][0]["data"]["fields"]
    expect(
        partial["outcome"] == "DRAFT"
        and fields["qty_kg"] == 25
        and fields["locality_id"] is None
        and fields["pickup_mode"] is None
        and fields["ask_rate_paise_per_kg"] is None,
        "Missing terms inferred",
    )
    from intelligence.dialogue import tr

    expect(
        all(
            tr("en", k) in partial["text"]
            for k in ["missing", "price", "place", "dates", "split"]
        ),
        "Clarification did not group the missing fields",
    )
    before = current()
    for _ in range(2):
        unclear = say("change to 20 kg or 40 kg")
        expect(
            unclear["outcome"] == "CLARIFICATION" and "form" in unclear["text"].lower(),
            "Repeated ambiguity needs explicit correction or form",
        )
    expect(
        current()["active_card"] == before["active_card"] and drafts() == start + 1,
        "Ambiguity changed saved terms",
    )
    initial = drafts()
    malformed = say("new draft Sell Tomato 15 kg and Potato")
    expect(
        malformed["outcome"] == "CLARIFICATION" and drafts() == initial,
        "Incomplete compound input partially saved",
    )
    compound = say("new draft Sell Tomato 15 kg and Potato 12 kg")
    inserted = drafts() - initial
    expect(
        compound["outcome"] == "DRAFT"
        and inserted == 2
        and sorted(card["data"]["fields"]["qty_kg"] for card in compound["cards"])
        == [12, 15],
        "Multi-commodity draft mismatch",
    )
    me = t.seller.me().json_data
    saved = c.patch(
        "me/preferences",
        json=dict(
            expected_version=me["version"],
            patch=dict(
                produce_at_registered_locality=True, produce_pickup_mode="BUYER_PICKUP"
            ),
        ),
    )
    expect(saved.status_code == 200, "Cannot confirm pickup preferences")
    from datetime import timedelta

    day = (t.ready + timedelta(days=3)).date().isoformat()
    complete = say(
        f"new draft Sell Tomato 37 kg at ₹24 per kg ready {t.pickup} available through {day} divisible"
    )
    card = complete["cards"][0]["data"]
    terms = card["fields"]
    expect(
        terms["locality_id"] == me["locality_id"]
        and terms["pickup_mode"] == "BUYER_PICKUP"
        and terms["qty_kg"] == 37
        and terms["ask_rate_paise_per_kg"] == 2400,
        "One-shot terms mismatch",
    )
    task = complete["task_ref"]
    resumed = c.post("wishu/tasks/" + task["id"] + "/resume", json=task)
    expect(
        resumed.status_code == 200 and resumed.json()["active_task"] == task,
        "Lost draft on resume",
    )
    review = say("publish")
    payload = review["cards"][0]["data"]["canonical_display"]
    origins = [
        dict(
            origin=card["origins"][field],
            visible_in_review=payload.get(label) == card["origins"][field]
            and payload[field] == terms[field],
        )
        for field, label in [
            ("locality_id", "locality_origin"),
            ("pickup_mode", "pickup_origin"),
        ]
    ]
    expect(
        review["outcome"] == "APPROVAL_REQUIRED"
        and t.one(
            "SELECT count(*) AS n FROM listings WHERE seller_id=%s", t.s["user_id"]
        )["n"]
        == 1,
        "Draft bypassed publication review",
    )
    elapsed = round((monotonic() - started) * 1000, 2)
    check.assert_clarification_defaults_and_turn_lifecycle(
        turn_result=dict(turn_count=len(outcomes), elapsed_ms=elapsed),
        profile_defaults_applied=origins,
        multi_commodity_inserted_count=inserted,
        multi_commodity_expected_count=2,
    )
    result = observation(
        "confirmed_sources_in_review",
        2,
        sum(o["visible_in_review"] for o in origins),
        [saved.status_code, resumed.status_code],
    )
    result["detail"] = {
        "profile": "local structured processing without live AI",
        "turn_count": len(outcomes),
        "elapsed_ms": elapsed,
        "outcomes": outcomes,
    }
    return result


def run(driver, recorder, ids):
    probes = {
        "OBL_WISHU_01": contracts,
        "OBL_WISHU_03": resilience,
        "OBL_WISHU_02": lifecycle,
    }
    try:
        t = Trade(driver)
        token = local_app(t)
        from adapters.wishu_http import gateway
        from bootstrap.app import app
        from fastapi.testclient import TestClient

        if gateway.models or gateway.listeners or gateway.speaker:
            raise BlockedExternalDependency(
                "SYNTHETIC_ONLY", "Use an unconfigured local profile"
            )
    except Exception as exc:
        for cid in ids:
            recorder.record_case(
                cid,
                "NOT_RUN" if isinstance(exc, BlockedExternalDependency) else "FAIL",
                error=type(exc).__name__,
            )
        return recorder.summarize()
    with TestClient(
        app,
        base_url="http://127.0.0.1/api/v1/",
        cookies={"mv_session": token},
        headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": t.seller.csrf_token},
    ) as client:
        for cid, probe in probes.items():
            try:
                result = probe(t, client, gateway)
            except Exception as exc:
                recorder.record_case(cid, "FAIL", error=type(exc).__name__)
            else:
                recorder.record_case(
                    cid,
                    "PASS",
                    detail=result.pop(
                        "detail",
                        {
                            "profile": "synthetic transports, actual application and PostgreSQL"
                        },
                    ),
                    **result,
                )
    for cid in ids:
        if cid not in probes:
            recorder.record_case(
                cid,
                "NOT_RUN",
                error="Live Google capability evidence required",
            )
    return recorder.summarize()
