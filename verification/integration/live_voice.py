"""Authorization race probes. Original WAV bytes, local PostgreSQL and synthetic STT/TTS only."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from . import history_voice_suite as check
from .live_history import challenge, speech, audio_bytes
from .live_commerce import expect
from .live_identity import observation


def fresh(t):
    t.lot = t.publish()
    t.before = t.stock(t.lot)
    return t.pending(t.standalone())


def capture(client, path, headers, data):
    return client.post(path + "/recording", headers=headers, content=data)


def conflict(client, path, headers, data, first, code):
    retry = capture(client, path, headers, data)
    expect(
        first.status_code == retry.status_code == 409
        and first.json()["code"] == retry.json()["code"] == code
        and retry.json()["replayed"]
        and first.json()["recorded_action_outcome"] == retry.json()["recorded_action_outcome"],
        "Conflict changed on replay",
    )


def race(t, client, listener, view, data, compete):
    # Wait until the capture transaction commits. Hold only the synthetic
    # recognizer, never an application database connection.
    path, headers = challenge(client, view)
    arrived = Event()
    release = Event()
    original = listener.transcribe

    async def delay(*args):
        arrived.set()
        expect(release.wait(6), "Recognizer wait expired")
        return await original(*args)

    with patch.object(listener, "transcribe", delay), ThreadPoolExecutor(1) as thread:
        future = thread.submit(capture, client, path, headers, data)
        try:
            expect(arrived.wait(6), "Recording was not captured")
            result = compete()
        finally:
            release.set()
        response = future.result(timeout=10)
    return result, response, path, headers


def observed(t, login):
    from adapters.access import engine
    from sqlalchemy import event

    with speech(t) as (client, listener):
        oid, view = fresh(t)
        initial = t.stock(t.lot)["kg"]
        data = audio_bytes(43)
        bad = client.post(
            "proposals/" + view["id"] + "/voice/readback",
            json={"expected_hash": "0" * 64},
        )
        expect(bad.status_code == 409, "Wrong hash allowed")

        def manual():
            return t.decide(t.seller, view)

        attempt, voice, path, headers = race(t, client, listener, view, data, manual)
        expect(
            attempt.status == 409 and voice.status_code == 200,
            "Manual/voice serialization failed",
        )
        outcome = voice.json()["recorded_action_outcome"]
        expect(
            outcome["status"] == "COMMITTED", "Expected one successful voice commitment"
        )
        state = t.stock(t.lot)
        agreement_count = t.state(oid)["agreement_count"]
        replayed = capture(client, path, headers, data)
        again = capture(client, path, {**headers, "Idempotency-Key": uuid4().hex}, data)
        expect(
            replayed.json()["replayed"]
            and replayed.json()["recorded_action_outcome"] == outcome,
            "Lost response changed outcome",
        )
        reinvoked = listener.calls != 1
        key = {"action_key": headers["Idempotency-Key"]}

        def status():
            return client.post(path + "/status", json=key).json()["result"]

        with t.connect() as conn:
            conn.execute("LOCK TABLE offers IN ACCESS EXCLUSIVE MODE")
            unknown = status()
        actual = status()
        recovered = (
            actual["recorded_action_outcome"] == outcome
            and actual["current_offer_state"]["state"] == "COMMITTED"
        )
        expect(
            recovered
            and unknown["current_state_status"] == "UNKNOWN"
            and unknown["current_offer_state"] is None,
            "Reconciliation guessed a result",
        )
        oid, view = fresh(t)
        path, headers = challenge(client, view)
        ttl = t.one(
            """SELECT extract(epoch FROM ((voice_review->>'expires')::timestamptz-(voice_review->>'consent_at')::timestamptz)) AS ttl,
           extract(epoch FROM (expires_at-(voice_review->>'consent_at')::timestamptz)) AS remaining FROM proposals WHERE id=%s""",
            view["id"],
        )
        csrf = capture(client, path, {**headers, "X-CSRF-Token": "invalid"}, data)
        expect(csrf.status_code == 403, "Missing CSRF guard")
        duplicate = capture(client, path, headers, data)
        conflict(client, path, headers, data, duplicate, "VOICE_DUPLICATE_AUDIO")
        expect(
            listener.calls == 1 and t.stock(t.lot)["agreements"] == 0,
            "Duplicate audio executed",
        )
        counter = t.post(
            t.seller,
            f"/offers/{oid}/counter-review",
            dict(
                expected_version=1, qty_kg=300, rate_paise_per_kg=2503, pickup=t.pickup
            ),
        )
        edited, late, stale_path, stale_headers = race(
            t,
            client,
            listener,
            view,
            audio_bytes(44),
            lambda: t.decide(t.seller, counter),
        )
        expect(
            edited.status == 200 and t.state(oid)["version"] == 2,
            "Counteroffer did not update terms",
        )
        conflict(client, stale_path, stale_headers, audio_bytes(44), late, "STALE")
        expect(listener.calls == 2, "Stale decision transcribed again")
        stale_result = client.post(
            stale_path + "/status",
            json={"action_key": stale_headers["Idempotency-Key"]},
        ).json()["result"]
        delta = t.stock(t.lot)["kg"] - t.before["kg"]
        expect(
            t.state(oid)["agreement_count"] == 0 and delta == 0, "Stale voice committed"
        )
        oid, view = fresh(t)
        path, headers = challenge(client, view)

        def fail_insert(conn, cursor, statement, params, context, many):
            if (
                statement.strip().startswith("INSERT INTO turns")
                and "voice_audio" in statement
            ):
                cursor.execute(
                    "DO $$ BEGIN RAISE EXCEPTION 'fixture unavailable' USING ERRCODE='53100'; END $$"
                )

        earlier = t.state(oid), t.stock(t.lot)
        event.listen(engine, "before_cursor_execute", fail_insert)
        try:
            failed = capture(client, path, headers, audio_bytes(45))
        finally:
            event.remove(engine, "before_cursor_execute", fail_insert)
        expect(
            failed.status_code == 503
            and t.one(
                "SELECT count(*) n FROM turns WHERE voice_action_key=%s",
                headers["Idempotency-Key"],
            )["n"]
            == 0,
            "Failed evidence left attempt",
        )
        failed_state = t.stock(t.lot)
        expect((t.state(oid), failed_state) == earlier, "Fault changed commercial state")
        fallback = t.decide(t.seller, view)
        expect(
            fallback.status == 200 and t.state(oid)["agreement_count"] == 1,
            "Fallback unavailable",
        )
        oid, view = fresh(t)
        path, headers = challenge(client, view)
        t.post(t.seller, "/auth/logout", {})
        revoked = capture(client, path, headers, audio_bytes(46))
        expect(t.stock(t.lot)["agreements"] == 0, "Revoked session executed")
        expect(t.seller.login(**login).status == 200, "Fixture login failed")
        return {
            "ttl": float(ttl["ttl"]),
            "remaining": float(ttl["remaining"]),
            "reused": again.status_code,
            "duplicate": duplicate.status_code,
            "changed": late.status_code,
            "logout": revoked.status_code,
            "wins": agreement_count,
            "unknown": unknown["current_state_status"],
            "recovered": recovered,
            "error": failed.status_code,
            "mutations": failed_state["agreements"],
            "fallback": fallback.status,
            "repeated_stt": reinvoked,
            "guard": stale_result["recorded_action_outcome"]["status"],
            "delta": delta,
            "stock": state["kg"],
            "initial": initial,
            "quantity": state["committed"],
            "decision": outcome["status"],
            "live": actual["current_offer_state"]["state"],
        }


def authorization(r):
    check.assert_v03_challenge_binding_and_replay_guards(
        challenge_ttl_s=r["ttl"],
        proposal_remaining_ttl_s=r["remaining"],
        reused_challenge_status=r["reused"],
        prerecorded_replay_status=r["duplicate"],
        changed_terms_status=r["changed"],
        revoked_session_status=r["logout"],
        simultaneous_manual_voice_winners=r["wins"],
        unknown_reconciliation_outcome=r["unknown"],
        reconciled_with_same_action_key=r["recovered"],
    )
    return observation(
        "recorded_replay_blocked",
        409,
        r["duplicate"],
        [r["duplicate"], r["changed"], r["logout"]],
    )


def failure(r):
    check.assert_v05_evidence_failure_and_replay_recovery(
        evidence_store_failure_status=r["error"],
        commercial_mutations_on_evidence_failure=r["mutations"],
        manual_fallback_status=r["fallback"],
        stt_reinvoked_on_idempotent_replay=r["repeated_stt"],
        failed_guard_recorded_outcome=r["guard"],
        failed_guard_stock_delta=r["delta"],
        unknown_outcome_after_db_error=r["unknown"],
        reconciled_by_stable_action_key=r["recovered"],
    )
    return observation(
        "capture_rollback", 0, r["mutations"], [r["error"], r["fallback"]]
    )


def concurrency(r):
    check.assert_v06_voice_concurrency_and_reconciliation(
        simultaneous_agreements_committed=r["wins"],
        stock_before_kg=r["initial"],
        stock_after_kg=r["stock"],
        agreed_qty_kg=r["quantity"],
        changed_terms_voice_status=r["changed"],
        historical_action_outcome=r["decision"],
        live_current_offer_state=r["live"],
    )
    return observation("single_winner", 1, r["wins"], [r["changed"]])
