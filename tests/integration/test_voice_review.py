"""Real PostgreSQL and exact audio bytes with synthetic speech-provider responses."""

import io
import os
import time
import wave
from datetime import UTC, datetime, timedelta
from secrets import randbelow, token_urlsafe
from typing import ClassVar
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from adapters import voice_review
from adapters.access import Sql, engine
from authorization.spoken import classify
from bootstrap.app import app
from intelligence.contracts import ProviderError, TranscriptResult


@pytest.fixture(autouse=True)
def private_evidence_key(tmp_path, monkeypatch):
    key = tmp_path/"synthetic.key"
    key.write_bytes(os.urandom(32))
    key.chmod(0o600)
    monkeypatch.setenv("VOICE_EVIDENCE_KEY_FILE", str(key))


def client() -> TestClient:
    peer = f"127.{1 + randbelow(250)}.{randbelow(255)}.{1 + randbelow(254)}"
    return TestClient(app, base_url="http://127.0.0.1/api/v1/", client=(peer, 50000),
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
        rows = Sql(conn).all("SELECT id,provider_transcript,voice_metadata,voice_audio FROM turns WHERE voice_action_key=:key",
                             key=headers["Idempotency-Key"])
    assert len(rows) == 1 and rows[0]["provider_transcript"] is None
    assert bytes(rows[0]["voice_audio"]) != audio and len(rows[0]["voice_audio"]) == len(audio)
    if utterance:
        assert utterance not in str(rows[0]["voice_metadata"])
    evidence = f"voice/evidence/{rows[0]['id']}"
    assert seller.get(evidence).content == audio
    details=seller.get(evidence+"/details").json()
    assert details["provider_transcript"]==utterance and details["verified"] is True
    assert details["review"]["hash"]==proposal["hash"] and details["outcome"]["status"]==expected
    assert other.get(evidence+"/details").status_code==404
    assert other.get(evidence).status_code == 404
    if expected=="PUBLISHED":
        verify_retention(seller,rows[0]["id"],path)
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
    monkeypatch.setattr(voice_review, "LEASE_SECONDS", 3)
    barrier = Barrier(2)

    def capture(args):
        pid,key,nonce,_ = args
        barrier.wait(timeout=5)
        return voice_review.capture(owner,pid,key,nonce,audio)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(capture, attempts))
    assert sorted(bool(prior) for _,_,prior,_ in results)==[False,True]
    for (pid,key,nonce,h),(attempt,new,duplicate,locale) in sorted(zip(attempts,results,strict=True),key=lambda x:not x[1][2]):
        assert new and locale=="en"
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
            assert bytes(row["voice_audio"])!=audio.data
        assert seller.get(f"voice/evidence/{attempt}").content==audio.data
        if not duplicate:
            from adapters.evidence_retention import recover, hold, purge
            with engine.begin() as conn:
                sql=Sql(conn)
                recover(sql,100)
                assert sql.one("SELECT status FROM turns WHERE id=:id",id=attempt)["status"]=="RUNNING"
            time.sleep(3.05)
            with engine.connect() as conn:
                sql=Sql(conn)
                assert hold(sql,attempt,True)==1
                assert recover(sql,100)>=1
                assert recover(sql,100)==0
                purge(sql,100)
                assert sql.one("SELECT status,voice_held,voice_audio IS NOT NULL AS retained FROM turns WHERE id=:id",
                               id=attempt)=={"status":"FAILED","voice_held":True,"retained":True}
                assert sql.one("SELECT state,voice_review,execution_outcome FROM proposals WHERE id=:id",id=pid)=={
                    "state":"PENDING","voice_review":None,"execution_outcome":None}
                # Preserve the original status-driven recovery assertion independently.
                conn.rollback()
        if duplicate:
            voice_review.finalize(owner,pid,attempt,key,None,"VOICE_DUPLICATE_AUDIO")
        expected="VOICE_DUPLICATE_AUDIO" if duplicate else "VOICE_INTERRUPTED"
        recovered=post(seller,status,{"action_key":key})
        assert not recovered["pending"]
        assert recovered["result"]["recorded_action_outcome"]=={"status":expected}
        assert voice_review.check_recording(owner,pid,key,nonce,audio)=={"status":expected}
        assert seller.get(path).json()["state"]=="PENDING"
        assert post(seller,path+"/decision",manual)["recorded_action_outcome"]["status"]=="PUBLISHED"


def test_envelope_rejects_tamper_attempt_swap_and_unavailable_key(monkeypatch):
    from adapters import evidence
    from shared.core import Fault

    actor, attempt = uuid4(), uuid4()
    original = os.urandom(1048576)
    ciphertext, header = evidence.seal(actor, attempt, "audio", original)
    assert len(ciphertext) == len(original)
    assert evidence.unseal(actor, attempt, "audio", ciphertext, header) == original
    for owner, ref, content in [
        (uuid4(), attempt, ciphertext), (actor, uuid4(), ciphertext), (actor, attempt, ciphertext[:-1]),
    ]:
        with pytest.raises(Fault) as exc:
            evidence.unseal(owner, ref, "audio", content, header)
        assert exc.value.code == "EVIDENCE_INTEGRITY"
    monkeypatch.delenv("VOICE_EVIDENCE_KEY_FILE")
    assert not evidence.ready()
    with pytest.raises(Fault) as unavailable:
        evidence.unseal(actor,attempt,"audio",ciphertext,header)
    assert unavailable.value.code == "EVIDENCE_KEY_UNAVAILABLE"


def verify_retention(seller, attempt, proposal_path):
    """Expired fixture and controls live only in the enclosing rollback."""
    from sqlalchemy.exc import IntegrityError
    from adapters.evidence_retention import hold, purge

    before = seller.get(proposal_path+"/outcome").json()
    expired = uuid4()
    with engine.connect() as connection:
        sql = Sql(connection)
        for statement in [
            "UPDATE turns SET voice_audio=NULL WHERE id=:id",
            "UPDATE turns SET voice_metadata='{}'::jsonb WHERE id=:id",
            "UPDATE turns SET safe_result=NULL WHERE id=:id",
            "DELETE FROM turns WHERE id=:id",
        ]:
            with pytest.raises(IntegrityError), sql.savepoint():
                sql.run(statement, id=attempt)
        sql.run("""INSERT INTO turns(id,conversation_id,actor_id,client_turn_id,generation,request_hash,
                    target_kind,target_id,status,expires_at,prompt_version,modality,locale,voice_audio,
                    voice_sha256,voice_mime,voice_session_id,voice_action_key,voice_metadata,voice_expires_at,safe_result)
                  SELECT :new,conversation_id,actor_id,:new,generation,request_hash,target_kind,target_id,status,
                         expires_at,prompt_version,modality,locale,voice_audio,voice_sha256,voice_mime,voice_session_id,
                         :key,voice_metadata,clock_timestamp()-interval '1 year',safe_result FROM turns WHERE id=:id""",
                new=expired,key=uuid4().hex,id=attempt)
        assert hold(sql, expired, True)==1
        purge(sql,1)
        assert sql.one("SELECT voice_audio FROM turns WHERE id=:id",id=expired)["voice_audio"] is not None
        assert hold(sql, expired, False)==1
        assert purge(sql,1)==1
        row=sql.one("SELECT * FROM turns WHERE id=:id",id=expired)
        assert row["voice_audio"] is None and row["voice_metadata"] is None and row["voice_purged_at"]
        assert row["safe_result"]==before["recorded_action_outcome"]
        assert sql.one("SELECT voice_audio FROM turns WHERE id=:id",id=attempt)["voice_audio"] is not None
        assert sql.one("SELECT count(*) n FROM activity_events WHERE entity_id=:id",id=expired)["n"]==3
        connection.rollback()
    assert seller.get(proposal_path+"/outcome").json()==before


def test_upgrade_legacy_evidence_round_trip(monkeypatch):
    from hashlib import sha256
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from adapters import evidence as vault
    from shared.core import canonical, Fault

    migration = ScriptDirectory(str(Path(__file__).resolve().parents[2]/"migrations")).get_revision("006").module
    original = wav()
    owner, attempt = uuid4(), uuid4()
    metadata = {"duplicate_audio":False, "normalized":"yes i approve", "review":{"hash":"a"*64}}
    with engine.connect() as conn:
        sql=Sql(conn)
        # Only a temporary 005 projection is visible to the migration on this connection.
        conn.exec_driver_sql("""CREATE TEMP TABLE turns (
            id uuid PRIMARY KEY, actor_id uuid, voice_audio bytea, voice_mime text, voice_sha256 text,
            voice_metadata jsonb, provider_transcript text, safe_result jsonb, modality text
        ) ON COMMIT DROP""")
        sql.run("""INSERT INTO turns VALUES (:id,:actor,:audio,'audio/wav',:sha,
                CAST(:meta AS jsonb),'Yes I approve.',CAST(:result AS jsonb),'VOICE_DECISION')""",
                id=attempt,actor=owner,audio=original,sha=sha256(original).hexdigest(),
                meta=canonical(metadata),result=canonical({"status":"PUBLISHED"}))
        with Operations.context(MigrationContext.configure(conn)):
            with monkeypatch.context() as missing:
                missing.delenv("VOICE_EVIDENCE_KEY_FILE")
                with pytest.raises(Fault), sql.savepoint():
                    migration.seal_existing()
                assert bytes(sql.one("SELECT voice_audio FROM turns")["voice_audio"])==original
            migration.seal_existing()
            migration.seal_existing()
        row=sql.one("SELECT * FROM turns")
        stored=row["voice_metadata"]
        capture=vault.restore(owner,attempt,"capture",stored["capture"])
        result=vault.restore(owner,attempt,"interpretation",stored["interpretation"])
        assert row["provider_transcript"] is None and bytes(row["voice_audio"])!=original
        assert vault.unseal(owner,attempt,"audio",bytes(row["voice_audio"]),capture["audio_header"])==original
        assert result["provider_transcript"]=="Yes I approve." and result["normalized"]=="yes i approve"
        assert result["outcome"]==row["safe_result"] and capture["review"]==metadata["review"]
        conn.rollback()


@pytest.mark.parametrize(("language","outcome","price"),[
    ("hi","REJECTED","2 रुपये और 93 पैसे प्रति किलो"),
    ("te","PUBLISHED","2 రూపాయలు 93 పైసలు కిలోకు"),
])
def test_verified_profile_language_binds_readback_and_decision(monkeypatch,language,outcome,price):
    from authorization.spoken import PHRASES
    from adapters.google_speech import LOCALES

    class Speaker:
        voices={"en":"synthetic",language:"synthetic"}

        async def synthesize(self,speech,locale,deadline):
            assert locale==language
            assert price in speech.text and PHRASES[language][0] in speech.text
            assert "ask_rate_paise_per_kg" not in speech.text
            return b"synthetic playback"

    class Listener:
        locales={"en",language}

        async def transcribe(self,audio,locale,deadline):
            assert locale==language
            phrase=PHRASES[language][int(outcome=="REJECTED")]
            return TranscriptResult(text=phrase,raw_text=phrase,confidence=.97,
                provider="synthetic",locale=LOCALES[language],mode="RECOGNIZED")

    monkeypatch.setenv("APP_ENV","local")
    monkeypatch.setenv("COOKIE_SECURE","0")
    monkeypatch.setenv("REVIEW_VOICE_VERIFIED_LOCALES","en")
    monkeypatch.setattr(voice_review.gateway,"listeners",(Listener(),))
    monkeypatch.setattr(voice_review.gateway,"speaker",Speaker())
    seller=client()
    profile=post(seller,"auth/register",{"username":"locale_"+uuid4().hex,"password":token_urlsafe(16),
        "role":"SELLER","language":language,"display_name":"Synthetic locale",
        "declared_locality":{"pin":"999999","district":"Example","state":"Synthetic","office_name":"Fixture","confirmed":True}})
    seller.headers["X-CSRF-Token"]=profile["csrf"]
    crop=seller.get("commodities?query=tomato").json()["items"][0]["id"]
    now=datetime.now(UTC)
    draft=post(seller,"seller/drafts",{"commodity_id":crop,"locality_id":profile["locality_id"],
        "pickup_mode":"BUYER_PICKUP","qty_kg":33,"ask_rate_paise_per_kg":293,"divisible":True,
        "ready_on":(now+timedelta(days=1)).date().isoformat(),"available_until":(now+timedelta(days=3)).isoformat()})
    proposal=post(seller,f"seller/drafts/{draft['id']}/publication-review",{"expected_revision":1})
    path=f"proposals/{proposal['id']}/voice"
    data={"expected_hash":proposal["hash"]}
    assert not seller.get(path).json()["available"]
    assert seller.post(path+"/readback",json=data).status_code==503
    monkeypatch.setenv("REVIEW_VOICE_VERIFIED_LOCALES","en,"+language)
    assert seller.get(path).json()["available"]
    assert seller.post(path+"/readback",json=data).status_code==200
    consent={**data,"consent_to_record":True}
    def switch(current,new):
        response=seller.patch("me/preferences",json={"expected_version":current["version"],"patch":{"language":new}})
        assert response.status_code==200
        return response.json()
    changed=switch(profile,"en")
    assert seller.post(path+"/challenge",json=consent).status_code==409
    switch(changed,language)
    assert seller.post(path+"/readback",json=data).status_code==200
    challenge=post(seller,path+"/challenge",consent)
    assert challenge["phrases"]==list(PHRASES[language])
    headers={"Content-Type":"audio/wav","X-Voice-Challenge":challenge["nonce"],"Idempotency-Key":uuid4().hex}
    result=seller.post(path+"/recording",headers=headers,content=wav())
    assert result.status_code==200 and result.json()["recorded_action_outcome"]["status"]==outcome
    evidence=seller.get("history/timeline?category=DECISION").json()["items"]
    item=next(entry["details"]["evidence_id"] for entry in evidence if "evidence_id" in entry["details"])
    assert seller.get("voice/evidence/"+item+"/details").json()["locale"]==language


@pytest.mark.parametrize("outcome", ["VOICE_DUPLICATE_AUDIO","STALE","EXPIRED","VOICE_CHALLENGE_INACTIVE"])
@pytest.mark.parametrize("replayed", [True, False])
def test_recorded_conflict_keeps_original_outcome(outcome, replayed):
    from fastapi import Response

    prior = {"status":outcome}
    response = Response()
    result = voice_review.recording_result(response, {
        "recorded_action_outcome":prior, "replayed":replayed, "current_state_status":"UNKNOWN",
    })
    assert response.status_code == 409
    assert result["code"] == outcome
    assert result["recorded_action_outcome"] == prior
    assert result["current_state_status"] == "UNKNOWN" and result["replayed"] is replayed


@pytest.mark.parametrize("code,status", [("NOT_FOUND",404),("FORBIDDEN",403)])
def test_durable_decision_survives_inaccessible_projection(monkeypatch,code,status):
    from adapters import review_http
    from shared.core import Fault, Principal

    def denied(*args):
        raise Fault(code,status)

    monkeypatch.setattr(review_http,"offer_state",denied)
    outcome = {"offer_id":str(uuid4()),"status":"COMMITTED"}
    view = review_http.reconcile(Principal(uuid4(),"SELLER",uuid4()),outcome,True)
    assert view["recorded_action_outcome"] == outcome
    assert view["current_state_status"] == "UNAVAILABLE"
    assert view["current_offer_state"] is None and view["agreement_id"] is None
