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
    recent = seller.get("reviews/recent").json()["items"]
    assert recent[0]["id"] == proposal["id"] and other.get("reviews/recent").json()["items"] == []
    recovered = post(seller,path+"/voice/status",{"action_key":headers["Idempotency-Key"]})
    assert recovered["result"]["recorded_action_outcome"] == response.json()["recorded_action_outcome"]
    assert other.get(path+"/outcome").status_code == 404
    if effective != "PENDING":
        assert seller.get(path+"/outcome").json()["recorded_action_outcome"] == response.json()["recorded_action_outcome"]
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


def test_simultaneous_identical_captures_and_interrupted_recovery(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from types import SimpleNamespace
    from uuid import UUID
    from shared.core import Principal
    from intelligence.contracts import AudioInput

    class Speaker:
        voices = {"en": "synthetic"}

        async def synthesize(self, speech, locale, deadline):
            return b"synthetic playback"

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    monkeypatch.setenv("REVIEW_VOICE_VERIFIED_LOCALES", "en")
    # No transcription method. Recovery or status must never invoke recognition.
    monkeypatch.setattr(voice_review.gateway, "listeners", (SimpleNamespace(locales={"en"}),))
    monkeypatch.setattr(voice_review.gateway, "speaker", Speaker())
    seller, alternate = client(), client()
    login = {"username": "lease_" + uuid4().hex, "password": token_urlsafe(16)}
    profile = post(seller, "auth/register", {**login, "role": "SELLER", "language": "en",
        "display_name": "Synthetic lease owner", "declared_locality": {
            "pin":"999999", "state":"Synthetic", "district":"Example", "office_name":"Testing", "confirmed":True}})
    seller.headers["X-CSRF-Token"] = profile["csrf"]
    with engine.begin() as conn:
        row = Sql(conn).one("SELECT id,user_id FROM sessions WHERE user_id=:owner", owner=profile["user_id"])
        owner = Principal(row["user_id"], "SELLER", row["id"])
    alternate.headers["X-CSRF-Token"] = post(alternate, "auth/login", login)["csrf"]
    crop = seller.get("commodities?query=tomato").json()["items"][0]["id"]
    now = datetime.now(UTC)
    attempts = []
    for qty in (28, 37):
        draft = post(seller, "seller/drafts", {"commodity_id":crop, "locality_id":profile["locality_id"],
            "pickup_mode":"BUYER_PICKUP", "qty_kg":qty, "ask_rate_paise_per_kg":710, "divisible":True,
            "ready_on":(now+timedelta(days=1)).date().isoformat(),"available_until":(now+timedelta(days=2)).isoformat()})
        proposal = post(seller, f"seller/drafts/{draft['id']}/publication-review", {"expected_revision": draft["version"]})
        path = "proposals/" + proposal["id"]
        data = {"expected_hash":proposal["hash"]}
        assert seller.post(path+"/voice/readback",json=data).status_code == 200
        nonce = post(seller,path+"/voice/challenge",{**data,"consent_to_record":True})["nonce"]
        attempts.append((UUID(proposal["id"]),uuid4().hex,nonce,proposal["hash"]))
    audio = AudioInput(data=wav(), mime="audio/wav")
    barrier = Barrier(2)

    def capture(args):
        pid,key,nonce,_ = args
        barrier.wait(timeout=5)
        return voice_review.capture(owner,pid,key,nonce,audio)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(capture, attempts))
    assert sorted(bool(prior) for _,_,prior in results)==[False,True]
    for (pid,key,nonce,h),(attempt,new,duplicate) in zip(attempts,results,strict=True):
        assert new
        path = f"proposals/{pid}"
        status = path+"/voice/status"
        assert post(seller,status,{})["pending"]
        assert alternate.post(status,json={"action_key":key}).status_code==404
        manual={"decision":"APPROVE","expected_hash":h}
        assert seller.post(path+"/decision",json=manual,headers={"Idempotency-Key":uuid4().hex}).status_code==409
        with engine.begin() as conn:
            sql=Sql(conn)
            row=sql.one("SELECT expires_at,voice_expires_at,voice_audio FROM turns WHERE id=:id",id=attempt)
            assert row["expires_at"]+timedelta(days=29)<row["voice_expires_at"]
            assert bytes(row["voice_audio"])==audio.data
            if not duplicate:
                sql.run("UPDATE turns SET expires_at=clock_timestamp()-interval '1 second' WHERE id=:id",id=attempt)
        if duplicate:
            voice_review.finalize(owner,pid,attempt,key,None,"VOICE_DUPLICATE_AUDIO")
        expected="VOICE_DUPLICATE_AUDIO" if duplicate else "VOICE_INTERRUPTED"
        recovered=post(seller,status,{"action_key":key})
        assert not recovered["pending"]
        assert recovered["result"]["recorded_action_outcome"]=={"status":expected}
        assert voice_review.check_recording(owner,pid,key,nonce,audio)=={"status":expected}
        assert seller.get(path).json()["state"]=="PENDING"
        assert post(seller,path+"/decision",manual)["recorded_action_outcome"]["status"]=="PUBLISHED"
