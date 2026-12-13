"""Consent, short-lived challenges and private decision evidence for the review dialog."""

import os
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from time import monotonic
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool

from adapters import evidence as vault
from adapters.evidence_retention import interrupt
from adapters.access import Sql, engine, principal
from adapters.audio_codec import CONFIRMATION_BYTES, recognition_wav
from adapters.google_speech import LOCALES
from adapters.review_http import handlers, reconcile
from adapters.wishu_http import gateway
from adapters.wishu_store import session
from authorization import review
from authorization.readback import speech_text
from authorization.spoken import PHRASES, assert_challenge, classify
from intelligence.contracts import AudioInput, CanonicalSpeech, Locale, ProviderError, TranscriptResult
from shared.core import Body, Fault, Principal, Uow, canonical, digest, require

router = APIRouter(tags=["Recorded review"])
LEASE_SECONDS = 20
SHASum = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Readback(Body):
    expected_hash: SHASum


class Consent(Readback):
    consent_to_record: StrictBool


def verified_locale(u: Uow, p: Principal) -> Locale | None:
    profile = u.one("SELECT language FROM profiles WHERE user_id=:actor", actor=p.user_id)
    locale = profile["language"] if profile else None
    if (vault.ready() and p.role in {"BUYER","SELLER"} and locale in PHRASES
        and locale in os.getenv("REVIEW_VOICE_VERIFIED_LOCALES","").split(",")
        and locale in getattr(gateway.speaker,"voices",{})
        and any(locale in getattr(listener,"locales",()) for listener in gateway.listeners)):
        return locale
    return None


def enabled_locale(u: Uow, p: Principal) -> Locale:
    locale = verified_locale(u,p)
    if not locale:
        raise Fault("VOICE_UNAVAILABLE",503)
    return locale


def pending(u: Uow, p: Principal, id: UUID, expected: str, *, locked: bool = False) -> review.Row:
    session(u, p)
    row = review.lookup(u, p, id, locked=locked)
    require(row["payload_hash"] == expected and review.effective(u, p, row, handlers) == "PENDING",
            "REVIEW_CHANGED", 409)
    return row


def write_binding(u: Uow, id: UUID, value: review.Row) -> None:
    u.run("UPDATE proposals SET voice_review=CAST(:value AS jsonb) WHERE id=:id", id=id, value=canonical(value))


@router.get("/proposals/{id}/voice")
def capabilities(id: UUID, p: Principal = Depends(principal)) -> dict[str, bool]:
    with engine.begin() as conn:
        u = Sql(conn)
        review.lookup(u, p, id)
        return {"available": verified_locale(u,p) is not None}


def readback_state(p: Principal, id: UUID, h: str, *, read: bool, expected: Locale | None = None) -> tuple[str,Locale]:
    with engine.begin() as conn:
        u = Sql(conn)
        locale = enabled_locale(u,p)
        row = pending(u, p, id, h, locked=not read)
        binding = row["voice_review"] or {}
        if not read:
            resolve_capture(u, p, row)
            binding = row["voice_review"] or {}
        # A new readback may supersede an unsubmitted challenge. A recording already being interpreted must finish or expire.
        now = u.now()
        require(binding.get("phase") != "CAPTURED" or datetime.fromisoformat(binding["expires"]) <= now, "VOICE_CAPTURE_PENDING", 409)
        if read:
            return speech_text(row,locale),locale
        require(locale==expected,"VOICE_LOCALE_CHANGED",409)
        write_binding(u, id, {"phase": "READBACK", "locale":locale, "hash": h, "session": p.session_id,
                              "expires": min(row["expires_at"], now + timedelta(minutes=3))})
        return "",locale


@router.post("/proposals/{id}/voice/readback")
async def readback(id: UUID, data: Readback, p: Principal = Depends(principal)) -> Response:
    text,locale = await run_in_threadpool(readback_state, p, id, data.expected_hash, read=True)
    require(len(text) <= 2000 and len(text.encode("utf-8")) <= 5000, "VOICE_READBACK_TOO_LONG", 422)
    speaker = gateway.speaker
    require(speaker is not None, "VOICE_UNAVAILABLE", 503)
    assert speaker is not None
    o = monotonic() + 10
    try:
        content = await gateway.call((speaker,), lambda provider: provider.synthesize(CanonicalSpeech(text=text), locale, o), o)
    except ProviderError as problem:
        raise Fault("VOICE_UNAVAILABLE", 503) from problem
    await run_in_threadpool(readback_state, p, id, data.expected_hash, read=False, expected=locale)
    return Response(content=content, media_type="audio/mpeg")


@router.post("/proposals/{id}/voice/challenge")
def challenge(id: UUID, data: Consent, p: Principal = Depends(principal)) -> review.Row:
    require(data.consent_to_record, "VOICE_CONSENT_REQUIRED")
    nonce = token_urlsafe(32)
    with engine.begin() as conn:
        u = Sql(conn)
        locale = enabled_locale(u,p)
        row = pending(u, p, id, data.expected_hash, locked=True)
        now = u.now()
        assert_challenge(row["voice_review"] or {}, p, "READBACK", now, data.expected_hash)
        require(row["voice_review"].get("locale")==locale,"VOICE_LOCALE_CHANGED",409)
        expiry = min(row["expires_at"], now + timedelta(seconds=90))
        write_binding(u, id, {"phase": "ISSUED", "locale":locale, "hash": row["payload_hash"], "session": p.session_id,
                              "expires": expiry, "consent_at": now, "nonce": digest(nonce)})
    return {"nonce": nonce, "expires_at": expiry, "phrases": PHRASES[locale]}


def capture(p: Principal, id: UUID, key: str, nonce: str, audio: AudioInput) -> tuple[UUID, bool, review.Row | None,Locale]:
    fingerprint = sha256(audio.data).hexdigest()
    request_hash = recording_hash(id, nonce, audio.mime, fingerprint)
    # Create the owner conversation independently of the proposal lock.
    with engine.begin() as conn:
        u = Sql(conn)
        session(u, p)
        locale = enabled_locale(u,p)
        review.lookup(u, p, id)
        u.run("INSERT INTO conversations(user_id) VALUES(:owner) ON CONFLICT DO NOTHING", owner=p.user_id)
    with engine.begin() as conn:
        u = Sql(conn)
        session(u, p)
        # Distinct proposal locks cannot serialize a repeated recording. Take narrow
        # transaction locks in a consistent order before checking either uniqueness rule.
        for scope in ("key:" + key, "audio:" + fingerprint):
            u.one("SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))",
                  scope=f"review:{p.user_id}:{scope}")
        row = review.lookup(u, p, id, locked=True)
        prior = exact_replay(u, p, key, request_hash)
        if prior:
            return prior["id"], False, prior["safe_result"], locale
        now = u.now()
        binding = row["voice_review"] or {}
        require(binding.get("locale")==locale,"VOICE_LOCALE_CHANGED",409)
        assert_challenge(binding, p, "ISSUED", now, row["payload_hash"])
        require(compare_digest(binding["nonce"], digest(nonce)), "VOICE_CHALLENGE_INACTIVE", 409)
        require(review.effective(u, p, row, handlers) == "PENDING", "REVIEW_CHANGED", 409)
        attempt = uuid4()
        lease = min(datetime.fromisoformat(binding["expires"]), now + timedelta(seconds=LEASE_SECONDS))
        duplicate = u.one("""SELECT 1 FROM turns WHERE actor_id=:actor AND voice_sha256=:sha LIMIT 1""",
                          actor=p.user_id, sha=fingerprint)
        metadata = {"locale": locale, "proposal_id": id, "review": review.view(row, "PENDING"),
                    "consent_at": binding["consent_at"], "challenge_sha256": binding["nonce"],
                    "captured_at": now, "length": len(audio.data), "duplicate_audio": duplicate is not None}
        encrypted, header = vault.seal(p.user_id, attempt, "audio", audio.data)
        metadata.update(mime=audio.mime, sha256=fingerprint, audio_header=header)
        stored = {"schema":"aes-gcm-v1", "duplicate_audio":duplicate is not None,
                  "capture":vault.protect(p.user_id,attempt,"capture",metadata)}
        written = u.run(
            """INSERT INTO turns(id,conversation_id,actor_id,client_turn_id,generation,request_hash,target_kind,
               target_id,status,expires_at,prompt_version,modality,locale,voice_audio,voice_sha256,voice_mime,
               voice_session_id,voice_action_key,voice_metadata,voice_expires_at)
               SELECT :id,id,:actor,:id,generation,:request,'PROPOSAL',:proposal,'RUNNING',:expires,
                      'recorded-review-v1','VOICE_DECISION',:locale,:audio,:sha,:mime,:session,:key,CAST(:metadata AS jsonb),
                      :retention FROM conversations WHERE user_id=:actor""",
            id=attempt, actor=p.user_id, request=request_hash, proposal=id, expires=lease,
            audio=encrypted, locale=locale, sha=fingerprint, mime=audio.mime, session=p.session_id, key=key,
            metadata=canonical(stored), retention=now + timedelta(days=30),
        )
        require(written == 1, "VOICE_EVIDENCE_UNAVAILABLE", 503)
        write_binding(u, id, {**binding, "phase": "CAPTURED", "attempt": attempt, "expires": lease})
    return attempt, True, {"duplicate": True} if duplicate else None,locale


def recording_hash(id: UUID, nonce: str, mime: str, fingerprint: str) -> str:
    return digest({"id": id, "audio": fingerprint, "nonce": nonce, "mime": mime})


def exact_replay(u: Uow, p: Principal, key: str, request_hash: str) -> review.Row | None:
    prior = u.one("""SELECT id,request_hash,status,safe_result,voice_session_id FROM turns
                    WHERE actor_id=:actor AND voice_action_key=:key""", actor=p.user_id, key=key)
    if prior is not None:
        require(prior["voice_session_id"] == p.session_id and prior["request_hash"] == request_hash,
                "IDEMPOTENCY_MISMATCH", 409)
    return prior


def resolve_capture(u: Uow, p: Principal, proposal: review.Row) -> None:
    """Proposal lock held. Never call a provider or execute a decision while recovering."""
    binding = proposal["voice_review"] or {}
    if binding.get("phase") != "CAPTURED":
        return
    row = u.one("""SELECT id, expires_at, status FROM turns WHERE actor_id=:actor AND target_id=:proposal
                 AND modality='VOICE_DECISION' AND id=:attempt FOR UPDATE""",
                 actor=p.user_id, proposal=proposal["id"], attempt=binding["attempt"])
    if not row or row["status"] != "RUNNING":
        raise Fault("VOICE_EVIDENCE_UNAVAILABLE", 503)
    now = u.now()
    if min(row["expires_at"], datetime.fromisoformat(binding["expires"])) > now:
        return
    interrupt(u, proposal["id"], row["id"])
    proposal["voice_review"] = None


class CheckAttempt(Body):
    action_key: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{16,128}$")] | None = None


@router.post("/proposals/{id}/voice/status")
def recorded_status(id: UUID, data: CheckAttempt, p: Principal = Depends(principal)) -> review.Row:
    with engine.begin() as conn:
        u = Sql(conn)
        session(u, p)
        proposal = review.lookup(u, p, id, locked=True)
        resolve_capture(u, p, proposal)
        attempt = u.one("""SELECT status, safe_result FROM turns
            WHERE actor_id=:actor AND voice_session_id=:session AND target_id=:proposal
              AND modality='VOICE_DECISION' AND (CAST(:key AS text) IS NULL OR voice_action_key=:key)
            ORDER BY created_at DESC, id DESC LIMIT 1""",
            actor=p.user_id, session=p.session_id, proposal=id, key=data.action_key)
        if data.action_key and not attempt:
            raise Fault("ACTION_UNKNOWN", 404)
        if (proposal["voice_review"] or {}).get("phase")=="CAPTURED" and not data.action_key:
            return {"pending": True, "result": None}
        if not attempt or attempt["status"] == "RUNNING":
            return {"pending": bool(attempt), "result": None}
        result = attempt["safe_result"]
    return {"pending": False, "result": reconcile(p, result, True) if result else None}


def check_recording(p: Principal, id: UUID, key: str, nonce: str, audio: AudioInput) -> review.Row | None:
    with engine.begin() as conn:
        u = Sql(conn)
        session(u, p)
        proposal = review.lookup(u, p, id, locked=True)
        resolve_capture(u, p, proposal)
        prior = exact_replay(u, p, key, recording_hash(id, nonce, audio.mime, sha256(audio.data).hexdigest()))
        if prior is not None:
            return prior["safe_result"] or {"status": "VOICE_CAPTURE_PENDING"}
        locale = enabled_locale(u,p)
        binding = proposal["voice_review"] or {}
        require(binding.get("locale")==locale,"VOICE_LOCALE_CHANGED",409)
        assert_challenge(binding, p, "ISSUED", u.now(), proposal["payload_hash"])
        require(compare_digest(binding["nonce"], digest(nonce)), "VOICE_CHALLENGE_INACTIVE", 409)
    return None


def finalize(p: Principal, id: UUID, attempt: UUID, key: str, recognized: TranscriptResult | None,
             reason: str | None) -> review.Row:
    decision = None
    normalized = None
    recorded: review.Row = {"status": "VOICE_UNCLEAR"}
    with engine.begin() as conn:
        u = Sql(conn)
        proposal = review.lookup(u, p, id)
        prior = u.one("""SELECT status, safe_result, expires_at,locale FROM turns WHERE actor_id=:actor
                      AND voice_session_id=:session AND target_id=:proposal AND id=:attempt AND voice_action_key=:key""",
                      actor=p.user_id, session=p.session_id, proposal=id, attempt=attempt, key=key)
        if not prior:
            raise Fault("NOT_FOUND", 404)
        if prior["status"] != "RUNNING":
            # No nested pool checkout. The caller can reconcile this terminal attempt by key.
            raise Fault("VOICE_ATTEMPT_CHANGED", 409)
        if prior["expires_at"] <= u.now():
            reason = "VOICE_INTERRUPTED"
        locale = prior["locale"]
        if not reason and locale!=verified_locale(u,p):
            reason="VOICE_LOCALE_CHANGED"
        if recognized is not None and not reason:
            if recognized.segment_count != 1 or recognized.locale!=LOCALES.get(locale) or recognized.mode!="RECOGNIZED":
                reason="VOICE_UNCLEAR"
            else:
                decision, normalized = classify(recognized.raw_text or "", locale, recognized.confidence)
        if decision is not None and reason is None:
            try:
                with u.savepoint():
                    recorded, _ = review.decide(u, p, id, key, decision, proposal["payload_hash"], handlers,
                                                voice_attempt=attempt)
            except Fault as problem:
                if problem.status not in (401, 409):
                    raise
                recorded = {"status": problem.code}
        elif reason:
            recorded = {"status": reason}
        # An old attempt cannot erase a newer binding or change a terminal proposal.
        u.run("""UPDATE proposals SET voice_review=NULL WHERE id=:id AND state='PENDING'
                 AND execution_outcome IS NULL AND voice_review->>'attempt'=:attempt""", id=id, attempt=str(attempt))
        meta: review.Row = {"decision": decision, "finished_at": u.now(), "normalized": normalized,
                "transcript_origin": recognized.mode if recognized else None,
                "provider": recognized.provider if recognized else None,
                "model": recognized.model if recognized else None,
                "confidence": recognized.confidence if recognized else None}
        meta.update(provider_transcript=recognized.raw_text if recognized else None,
                    recognized_text=recognized.text if recognized else None, outcome=recorded)
        protected = vault.protect(p.user_id,attempt,"interpretation",meta)
        updated = u.run("""UPDATE turns SET safe_result=CAST(:result AS jsonb),status='COMPLETED',
                 voice_metadata=voice_metadata || CAST(:meta AS jsonb) WHERE id=:attempt AND status='RUNNING'""",
              attempt=attempt, result=canonical(recorded), meta=canonical({"interpretation":protected}))
        if updated != 1:
            # A concurrent status check may have expired the lease while waiting for parent locks.
            raise Fault("VOICE_ATTEMPT_CHANGED", 409)
    return reconcile(p, recorded, False)


def recording_result(response: Response, result: review.Row) -> review.Row:
    """Replay the same conflict without losing the durable attempt or current state."""
    outcome = result["recorded_action_outcome"]["status"]
    if outcome in {"VOICE_DUPLICATE_AUDIO", "STALE", "EXPIRED", "VOICE_CHALLENGE_INACTIVE"}:
        response.status_code = 409
        return {**result, "code": outcome}
    return result


@router.post("/proposals/{id}/voice/recording")
async def recording(
    id: UUID, req: Request, response: Response, key: Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_-]{16,128}$")],
    nonce: Annotated[str, Header(alias="X-Voice-Challenge", pattern=r"^[A-Za-z0-9_-]{43}$")],
    p: Principal = Depends(principal),
) -> review.Row:
    chunks = bytearray()
    async for block in req.stream():
        require(len(chunks) + len(block) <= CONFIRMATION_BYTES, "INVALID_SIZE", 413)
        chunks.extend(block)
    audio = AudioInput(data=bytes(chunks), mime=req.headers.get("content-type", "").split(";", 1)[0])
    replay = await run_in_threadpool(check_recording, p, id, key, nonce, audio)
    if replay is not None:
        return recording_result(response, await run_in_threadpool(reconcile, p, replay, True))
    deadline = monotonic() + 15
    try:
        wav = await recognition_wav(audio, deadline, confirmation=True)
    except ProviderError as problem:
        raise Fault("INVALID_CONFIRMATION_AUDIO", 422) from problem
    attempt, new, prior, locale = await run_in_threadpool(capture, p, id, key, nonce, audio)
    if not new:
        existing = await run_in_threadpool(reconcile, p, prior or {"status": "VOICE_CAPTURE_PENDING"}, True)
        return recording_result(response, existing)
    result = None
    reason = "VOICE_DUPLICATE_AUDIO" if prior else None
    if not reason:
        try:
            result = await gateway.call(tuple(listener for listener in gateway.listeners if locale in getattr(listener,"locales",())),
                                        lambda listener: listener.transcribe(AudioInput(data=wav, mime="audio/wav"), locale, deadline),
                                        deadline)
            if result.locale != LOCALES[locale] or result.mode != "RECOGNIZED":
                reason = "VOICE_UNCLEAR"
        except ProviderError:
            reason = "VOICE_TRANSCRIPTION_UNAVAILABLE"
    final = await run_in_threadpool(finalize, p, id, attempt, key, result, reason)
    return recording_result(response, final)


def verified_evidence(id: UUID, p: Principal) -> tuple[bytes, str, review.Row]:
    with engine.begin() as conn:
        u = Sql(conn)
        session(u, p)
        row = u.one("""SELECT voice_audio,voice_mime,voice_sha256,voice_metadata,voice_expires_at,safe_result
                     FROM turns WHERE id=:id AND actor_id=:owner AND modality='VOICE_DECISION'
                     AND voice_audio IS NOT NULL AND voice_expires_at>clock_timestamp()""",
                    id=id, owner=p.user_id)
        if not row:
            raise Fault("NOT_FOUND", 404)
        stored = row["voice_metadata"] or {}
        require(stored.get("schema")=="aes-gcm-v1", "EVIDENCE_UPGRADE_REQUIRED", 503)
        capture_info = vault.restore(p.user_id,id,"capture",stored.get("capture",""))
        audio = vault.unseal(p.user_id,id,"audio",bytes(row["voice_audio"]),capture_info.get("audio_header",""))
        require(len(audio)==capture_info["length"] and capture_info["mime"]==row["voice_mime"]
                and sha256(audio).hexdigest()==row["voice_sha256"]==capture_info["sha256"],"EVIDENCE_INTEGRITY",503)
        meta = vault.restore(p.user_id,id,"interpretation",stored["interpretation"]) if "interpretation" in stored else {}
        if meta:
            require(meta["outcome"]==row["safe_result"],"EVIDENCE_INTEGRITY",503)
        details = {key:capture_info[key] for key in ("locale","review","consent_at","captured_at","length","mime","sha256")}
        details.update(meta, verified=True, expires_at=row["voice_expires_at"], outcome=row["safe_result"])
        review.event(u, p.user_id, p.user_id, "VOICE_EVIDENCE_READ", "VOICE_EVIDENCE", id, {}, str(uuid4()))
    return audio,row["voice_mime"],details


@router.get("/voice/evidence/{id}/details")
def details(id: UUID, p: Principal = Depends(principal)) -> review.Row:
    return verified_evidence(id,p)[2]


@router.get("/voice/evidence/{id}")
def evidence(id: UUID, p: Principal = Depends(principal)) -> Response:
    audio,mime,_ = verified_evidence(id,p)
    return Response(content=audio, media_type=mime, headers={"Cache-Control":"private, no-store"})
