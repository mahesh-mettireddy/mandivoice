"""Real PostgreSQL and exact audio bytes with synthetic speech-provider responses."""

import io
import wave
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import ClassVar
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from adapters import voice_review
from adapters.access import Sql, engine
from authorization.spoken import classify
from bootstrap.app import app
from intelligence.contracts import ProviderError, TranscriptResult


def client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1/api/v1/", client=("127.0.0.1", 50000),
                      headers={"Origin": "http://127.0.0.1"})


def post(c: TestClient, path: str, payload: dict) -> dict:
    response = c.post(path, json=payload, headers={"Idempotency-Key": uuid4().hex})
    assert response.status_code == 200, (response.status_code, response.text)
    return response.json()


def wav(amplitude: int = 42) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes((amplitude.to_bytes(2, "little") + b"\0\0") * 4000)
    return buffer.getvalue()


@pytest.mark.parametrize(
    "utterance,confidence,expected,effective", [
        ("Yes I approve.", .99, "PUBLISHED", "EXECUTED"),
        ("No I reject.", .98, "REJECTED", "REJECTED"),
        ("Yes I approve if it is cheaper", .99, "VOICE_UNCLEAR", "PENDING"),
        ("Yes I approve.", None, "VOICE_UNCLEAR", "PENDING"),
        (None, None, "VOICE_TRANSCRIPTION_UNAVAILABLE", "PENDING"),
    ],
)
def test_decision_evidence_is_bound_and_private(monkeypatch, utterance, confidence, expected, effective):
    class Listener:
        locales = frozenset({"en"})

        async def transcribe(self, audio, locale, deadline):
            assert audio.mime == "audio/wav" and audio.data.startswith(b"RIFF") and locale == "en"
            if utterance is None:
                raise ProviderError("UNAVAILABLE")
            return TranscriptResult(text=utterance, raw_text=utterance, confidence=confidence,
                                    provider="GOOGLE_STT_V2", model="synthetic", locale="en-IN", mode="RECOGNIZED")

    class Speaker:
        voices: ClassVar[dict[str, str]] = {"en": "synthetic"}

        async def synthesize(self, speech, locale, deadline):
            assert "publish listing" in speech.text and "2 rupees and 93 paise" in speech.text
            return b"local test stand-in for audio"

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    monkeypatch.setenv("REVIEW_VOICE_VERIFIED_LOCALES", "en")
    monkeypatch.setattr(voice_review.gateway, "listeners", (Listener(),))
    monkeypatch.setattr(voice_review.gateway, "speaker", Speaker())
    seller, alternate_session, other = client(), client(), client()
    credentials = {"username": "voice_" + uuid4().hex, "password": token_urlsafe(16)}
    payload = {**credentials, "role": "SELLER", "language": "en", "display_name": "Synthetic Voice Seller",
               "declared_locality": {"pin": "999999", "state": "Synthetic", "district": "Fictional",
                                     "office_name": "Testing ward", "confirmed": True}}
    seller_profile = post(seller, "auth/register", payload)
    seller.headers["X-CSRF-Token"] = seller_profile["csrf"]
    alternate_session.headers["X-CSRF-Token"] = post(alternate_session, "auth/login", credentials)["csrf"]
    other.headers["X-CSRF-Token"] = post(other, "auth/register", {**payload, "username": "voice_" + uuid4().hex})["csrf"]
    crop = seller.get("commodities?query=tomato").json()["items"][0]["id"]
    now = datetime.now(UTC)
    draft = post(seller, "seller/drafts", {"commodity_id": crop, "locality_id": seller_profile["locality_id"],
                 "pickup_mode": "BUYER_PICKUP", "qty_kg": 25, "ask_rate_paise_per_kg": 293, "divisible": True,
                 "ready_on": (now + timedelta(days=1)).date().isoformat(),
                 "available_until": (now + timedelta(days=4)).isoformat()})
    proposal = post(seller, f"seller/drafts/{draft['id']}/publication-review", {"expected_revision": draft["version"]})
    path = f"proposals/{proposal['id']}"
    consent = {"expected_hash": proposal["hash"], "consent_to_record": True}
    assert seller.get(path + "/voice").json() == {"available": True}
    assert seller.post(path + "/voice/challenge", json=consent).status_code == 409
    assert seller.post(path + "/voice/readback", json={"expected_hash": proposal["hash"]}).status_code == 200
    assert seller.post(path + "/voice/challenge", json={**consent, "consent_to_record": False}).status_code == 422
    nonce = post(seller, path + "/voice/challenge", consent)["nonce"]
    audio = wav()
    headers = {"Content-Type": "audio/wav", "X-Voice-Challenge": nonce, "Idempotency-Key": uuid4().hex}
    assert seller.post(path + "/voice/recording", headers={**headers, "X-CSRF-Token": "invalid"}, content=audio).status_code == 403
    assert alternate_session.post(path + "/voice/recording", headers=headers, content=audio).status_code == 409
    assert seller.post(path + "/voice/recording", headers=headers, content=b"not wave").status_code == 422
    if expected == "PUBLISHED":
        with engine.begin() as conn:
            Sql(conn).run("""UPDATE proposals SET voice_review=jsonb_set(voice_review,'{expires}',
                          to_jsonb(clock_timestamp()-interval '1 second')) WHERE id=:id""", id=proposal["id"])
        assert seller.post(path + "/voice/recording", headers=headers, content=audio).status_code == 409
        assert seller.post(path + "/voice/readback", json={"expected_hash": proposal["hash"]}).status_code == 200
        headers["X-Voice-Challenge"] = post(seller, path + "/voice/challenge", consent)["nonce"]
    response = seller.post(path + "/voice/recording", headers=headers, content=audio)
    assert response.status_code == 200, response.text
    assert response.json()["recorded_action_outcome"]["status"] == expected
    assert seller.get(path).json()["state"] == effective
    repeat = seller.post(path + "/voice/recording", headers=headers, content=audio)
    assert repeat.json()["recorded_action_outcome"] == response.json()["recorded_action_outcome"]
    assert repeat.json()["replayed"] is True
    assert seller.post(path + "/voice/recording", headers=headers, content=wav(41)).status_code == 409
    assert seller.post(path + "/voice/recording", headers={**headers, "Idempotency-Key": uuid4().hex}, content=audio).status_code == 409
    with engine.begin() as conn:
        rows = Sql(conn).all("SELECT id,provider_transcript FROM turns WHERE voice_action_key=:key",
                             key=headers["Idempotency-Key"])
    assert len(rows) == 1 and rows[0]["provider_transcript"] == utterance
    evidence = f"voice/evidence/{rows[0]['id']}"
    assert seller.get(evidence).content == audio
    assert other.get(evidence).status_code == 404
    timeline = seller.get("history/timeline?category=DECISION").json()["items"]
    entry = next(item for item in timeline if item["id"] == str(rows[0]["id"]))
    assert entry["details"]["status"] == expected and "voice_audio" not in entry["details"]
    assert other.get("history/timeline?category=DECISION").json()["items"] == []
    if effective == "PENDING":
        manual = post(seller, path + "/decision", {"decision": "APPROVE", "expected_hash": proposal["hash"]})
        assert manual["recorded_action_outcome"]["status"] == "PUBLISHED"


def test_spoken_decision_requires_clear_supported_phrase():
    assert classify("YES I APPROVE.", "en", .95)[0] == "APPROVE"
    assert classify("yes", "en", .99)[0] is None
    assert classify("yes I approve but no I reject", "en", .99)[0] is None
    assert classify("no I reject", "hi", .99)[0] is None
    assert classify("yes I approve", "en", .7)[0] is None
