"""History contract probes with actual PostgreSQL, HTTP, and explicitly synthetic speech."""

from __future__ import annotations

import io
import os
import wave
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch
from uuid import UUID, uuid4

from . import history_voice_suite as check
from .api_client import UserSessionClient
from .live_commerce import Trade, expect, isolated_server, local_app, successful
from .live_identity import credentials, observation


def audio_bytes(amplitude=42):
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "uncompressed"))
        wav.writeframes((amplitude.to_bytes(2, "little") + b"\0\0") * 4000)
    return data.getvalue()


@contextmanager
def speech(t):
    from adapters.wishu_http import gateway
    from bootstrap.app import app
    from fastapi.testclient import TestClient
    from intelligence.contracts import TranscriptResult

    class Listener:
        locales = frozenset({"en"})
        calls = 0

        async def transcribe(self, audio, locale, deadline):
            self.calls += 1
            return TranscriptResult(
                text="Yes I approve.",
                raw_text=" Yes I approve. ",
                confidence=0.98,
                provider="TEST_ONLY",
                model="synthetic",
                locale="en-IN",
                mode="RECOGNIZED",
            )

    class Speaker:
        voices = {"en": "synthetic"}

        async def synthesize(self, speech, locale, deadline):
            expect(bool(speech.text), "Empty review prompt")
            return b"synthetic"

    listener = Listener()
    token = local_app(t)
    with TemporaryDirectory() as folder:
        key = Path(folder) / "fixture"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        with (
            patch.dict(
                os.environ,
                VOICE_EVIDENCE_KEY_FILE=str(key),
                REVIEW_VOICE_VERIFIED_LOCALES="en",
            ),
            patch.object(gateway, "listeners", (listener,)),
            patch.object(gateway, "speaker", Speaker()),
            TestClient(
                app,
                base_url="http://127.0.0.1/api/v1/",
                cookies={"mv_session": token},
                headers={
                    "Origin": "http://127.0.0.1",
                    "X-CSRF-Token": t.seller.csrf_token,
                },
            ) as client,
        ):
            yield client, listener


def text_turn(t, text):
    return t.post(
        t.seller,
        "/wishu/turn",
        dict(client_turn_id=str(uuid4()), modality="TEXT", text=text),
    )


def persistent(t, login):
    from adapters import wishu_http
    from adapters.access import Sql, engine
    from adapters.identity_http import authenticate
    from intelligence.contracts import TurnRequest

    local, start, stop = isolated_server(t)
    proc = start()
    try:
        user = UserSessionClient(local.config)
        for cookie in t.seller.cookie_jar:
            user.cookie_jar.set_cookie(cookie)
        user.csrf_token = t.seller.csrf_token
        first = dict(
            client_turn_id=str(uuid4()),
            modality="TEXT",
            text="Sell Tomato 51 kg at ₹25 per kg",
        )
        draft = t.post(user, "/wishu/turn", first)
        expect(
            draft == t.post(user, "/wishu/turn", first), "Duplicate changed response"
        )
        with speech(t) as (client, _):
            audio_id = str(uuid4())
            response = client.post(
                "wishu/turn",
                data={
                    "client_turn_id": audio_id,
                    "modality": "AUDIO",
                    "locale_hint": "en",
                },
                files={"audio": ("fixture.wav", audio_bytes(), "audio/wav")},
            )
            expect(
                response.status_code == 200
                and response.json()["transcript"] == "Yes I approve.",
                "Synthetic STT fixture failed",
            )
        correction = t.post(
            user,
            "/wishu/turn",
            dict(
                client_turn_id=str(uuid4()),
                modality="TEXT",
                text="My produce",
                correction_of=audio_id,
            ),
        )
        token = local_app(t)
        with engine.connect() as conn:
            p = authenticate(Sql(conn), token)
        request = TurnRequest(
            client_turn_id=uuid4(), modality="TEXT", text="at ₹29 per kg"
        )
        late = wishu_http._claim(p, request, None)

        def saved():
            return t.one(
                "SELECT to_jsonb(d) AS content FROM produce_drafts d WHERE id=%s",
                draft["task_ref"]["id"],
            )

        before = saved()
        t.post(user, f"/wishu/turns/{request.client_turn_id}/cancel", {})
        out = wishu_http._finish(p, late, None, None, monotonic() + 15, None)
        expect(out.outcome == "CANCELLED", "Late result accepted")
        one = t.read(user, "/wishu/history?limit=2")
        two = t.read(user, "/wishu/history?limit=2&cursor=" + one["next_cursor"])
        items = one["items"] + two["items"]
        expect(len(items) == 4 and not two["next_cursor"], "Incomplete history")
        expect(
            items[1]["corrected_text"] == "My produce"
            and items[1]["context_ref"]["correction_of"] == audio_id
            and items[1]["response_text"] == correction["text"]
            and items[2]["provider_transcript"] == " Yes I approve. "
            and items[3]["task_ref"] == draft["task_ref"]
            and items[0]["status"] == "CANCELLED",
            "Turn linkage changed",
        )
        count = t.one(
            "SELECT count(*) n FROM turns WHERE actor_id=%s AND client_turn_id=%s",
            t.s["user_id"],
            first["client_turn_id"],
        )["n"]
        t.post(user, "/auth/logout", {})
        expect(t.seller.me().status == 401, "Original session remained active")
    finally:
        stop(proc)
    proc = start()
    try:
        actor = UserSessionClient(local.config)
        successful(actor.login(**login))
        restored = t.read(actor, "/wishu/history")["items"]
        expect(restored == items, "History changed on restart")
        # A correction references its original utterance through correction_of. Keep the
        # raw STT only on its own row, join it by the saved turn key for this assertion.
        by_client = {x["client_turn_id"]: x for x in items}
        linked = [
            dict(
                x,
                provider_transcript=by_client[x["context_ref"]["correction_of"]][
                    "provider_transcript"
                ],
            )
            if x["corrected_text"]
            else x
            for x in items
        ]
        check.assert_h01_persistent_history_across_restart(
            linked,
            pagination_page_1=one,
            pagination_page_2=two,
            restarted_history_items=restored,
            duplicate_client_turn_inserted_count=count,
            late_cancelled_turn_mutated_state=saved() != before,
        )
    finally:
        stop(proc)
    successful(t.seller.login(**login))
    result = observation("retained_after_restart", 4, len(restored), t.codes)
    result["detail"] = {
        "transcript_source": "synthetic speech adapter",
        "restart": "local subprocess",
    }
    return result


def context(t):
    from adapters import wishu_http, wishu_store
    from intelligence.contracts import ProviderError
    from shared.core import canonical
    from fastapi.testclient import TestClient
    from bootstrap.app import app

    token = local_app(t)
    seen = []

    class Observe:
        async def interpret(self, request, deadline):
            seen.append(request)
            raise ProviderError("REFUSAL")

    before = t.read(t.seller, "/wishu/history?q=Tomato")["items"][-1]
    path = "/wishu/history/" + before["id"] + "/resume"
    task = t.post(t.seller, path, {})["active_task"]
    expect(task == before["task_ref"], "History resume mismatch")
    me = successful(t.seller.me())
    updated = successful(
        t.send(
            t.seller,
            "/me/preferences",
            dict(
                expected_version=me["version"],
                patch=dict(communication_style="Compact"),
            ),
            "PATCH",
        )
    )
    for _ in range(6):
        text_turn(t, "my offers")
    with (
        patch.object(wishu_http.gateway, "models", (Observe(),)),
        TestClient(
            app,
            base_url="http://127.0.0.1",
            cookies={"mv_session": token},
            headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": t.seller.csrf_token},
        ) as c,
    ):
        for phrase in ["my offers", "new draft"]:
            res = c.post(
                "/api/v1/wishu/turn",
                json=dict(modality="TEXT", client_turn_id=str(uuid4()), text=phrase),
            )
            expect(res.status_code == 200, "Prompt probe failed")
    payload = seen[0].model_dump(
        mode="json", include={"communication_style", "recent_statuses"}
    )
    expect(
        len(seen) == 2
        and not seen[1].recent_statuses
        and len(payload["recent_statuses"]) == 4
        and payload["communication_style"]
        == updated["preferences"]["communication_style"]
        == "Compact",
        "Context source mismatch",
    )
    upper = len(canonical(payload).encode())
    changed = successful(
        t.send(
            t.seller,
            "/seller/drafts/" + task["id"],
            dict(qty_kg=72, expected_revision=task["revision"]),
            "PATCH",
        )
    )
    before_stock = t.stock(t.lot)
    stale = t.send(t.seller, path, {})
    check.assert_h03_bounded_context_and_preference_safety(
        context_recent_turns_count=len(payload["recent_statuses"]),
        context_token_count=upper,
        max_context_tokens=wishu_store.HISTORY_CONTEXT_BYTES,
        injected_preferences=[
            {
                "origin": "CONFIRMED_PROFILE",
                "style": updated["preferences"]["communication_style"],
            }
        ],
        stale_history_authorized_commercial_action=t.stock(t.lot) != before_stock,
        resume_revalidated_live_versions=changed["version"] > task["revision"]
        and stale.status == 409,
    )
    result = observation("stale_resume", 409, stale.status, t.codes)
    result["detail"] = {
        "serialized_utf8_bytes_upper_bound": upper,
        "model": "synthetic observer",
    }
    return result


def challenge(client, view):
    path = "proposals/" + view["id"] + "/voice"
    body = {"expected_hash": view["hash"]}
    read = client.post(path + "/readback", json=body)
    expect(read.status_code == 200 and read.content, "Read-back failed")
    consent = client.post(path + "/challenge", json=dict(body, consent_to_record=True))
    expect(consent.status_code == 200, "Consent challenge failed")
    return path, {
        "Content-Type": "audio/wav",
        "X-Voice-Challenge": consent.json()["nonce"],
        "Idempotency-Key": uuid4().hex,
    }


def commit_voice(t, client):
    oid, final = t.pending(t.standalone())
    path, headers = challenge(client, final)
    response = client.post(path + "/recording", headers=headers, content=audio_bytes())
    expect(
        response.status_code == 200
        and response.json()["recorded_action_outcome"]["status"] == "COMMITTED",
        "Synthetic approval failed",
    )
    evidence = t.one(
        "SELECT id FROM turns WHERE actor_id=%s AND voice_action_key=%s",
        t.s["user_id"],
        headers["Idempotency-Key"],
    )
    url = "voice/evidence/" + str(evidence["id"])
    expect(
        client.get(url).content == audio_bytes()
        and client.get(url + "/details").json()["verified"],
        "No authentic fixture evidence",
    )
    return oid, url


def private_history(t, oid, url):
    from adapters.access import Sql, engine
    from adapters.identity_store import ArgonPasswords, Users

    secret = "fixture" + uuid4().hex
    text_turn(t, "my offers " + secret)
    rows = t.read(t.seller, "/wishu/history?q=" + secret)["items"]
    expect(
        len(rows) == 1 and secret in rows[0]["original_text"],
        "Positive control missing",
    )
    tid = rows[0]["id"]
    expect(
        not t.read(t.buyer, "/wishu/history?q=" + secret)["items"],
        "Foreign search exposed dialogue",
    )
    admin = UserSessionClient(t.driver.config)
    login = credentials()
    with engine.begin() as conn:
        uid = Users(Sql(conn)).seed_admin(
            login["username"],
            ArgonPasswords().hash(login["password"]),
            UUID(t.s["locality_id"]),
        )
    try:
        successful(admin.login(**login))
        data = t.read(admin, "/admin/stats")
        traces = t.read(admin, "/admin/requests?limit=100")["items"]
        expect(traces, "Missing request metrics")
        denied_admin = admin.request("GET", "/api/v1/" + url)
        expect(
            denied_admin.status == 403
            and denied_admin.json_data["code"] == "WISHU_ROLE",
            "Admin access to audio",
        )
    finally:
        with engine.begin() as conn:
            Sql(conn).run(
                "UPDATE users SET enabled=false WHERE id=:id AND role='ADMIN'", id=uid
            )

    def denied(path):
        res = t.buyer.request("GET", "/api/v1/" + path)
        expect(
            secret not in res.body_text
            and res.headers.get("cache-control") == "no-store",
            "Private response cached or exposed",
        )
        return res.status

    codes = [
        t.send(t.buyer, "/wishu/history/" + tid + "/resume", {}).status,
        denied("wishu/history?q=" + secret + "&cursor=" + tid),
        denied("wishu/history?cursor=" + tid),
        denied(url),
        denied("admin/stats"),
    ]
    check.assert_h02_history_and_evidence_isolation(
        cross_account_history_status=codes[0],
        cross_account_search_status=codes[1],
        cross_account_cursor_status=codes[2],
        cross_account_evidence_status=codes[3],
        customer_admin_status=codes[4],
        private_buyer_canary=secret,
        operational_logs=traces,
        admin_stats_payload=data,
        bilateral_offer_payload=t.read(t.buyer, "/offers/" + oid),
    )
    return observation(
        "account_isolation", 5, sum(c in (403, 404) for c in codes), codes
    )


def retention(t, client, url):
    from .live_ops import commercial_fingerprint, restore
    import psycopg

    def ledger():
        with psycopg.connect(t.dsn) as conn:
            return commercial_fingerprint(conn)

    history = t.read(t.seller, "/wishu/history")["items"]
    audio = next(item for item in history if item["modality"] == "AUDIO")
    count = t.one(
        "SELECT count(*) n FROM turns WHERE actor_id=%s AND modality IN ('TEXT','AUDIO') AND voice_audio IS NOT NULL",
        t.s["user_id"],
    )
    before = ledger()
    deleted = t.seller.request("DELETE", "/api/v1/wishu/history/" + audio["id"])
    expect(
        deleted.status == 204
        and all(
            x["id"] != audio["id"] for x in t.read(t.seller, "/wishu/history")["items"]
        ),
        "History retained",
    )
    row = t.one(
        "SELECT safe_result,provider_transcript,context_ref,response_text FROM turns WHERE id=%s",
        audio["id"],
    )
    expect(all(v is None for v in row.values()), "History data remained after deletion")
    after = ledger()
    evidence = client.get(url)
    recovered = restore(t)
    check.assert_h04_history_retention_and_canonical_integrity(
        delete_history_status=deleted.status,
        agreements_intact=before[0] == after[0],
        idempotency_rows_intact=before[1] == after[1],
        consented_evidence_under_policy_intact=evidence.status_code == 200
        and evidence.content == audio_bytes(),
        ordinary_conversation_audio_retained=count["n"] != 0,
        post_restore_agreements_and_idempotency_intact=recovered[
            "commercial_rows_intact"
        ],
    )
    return observation(
        "ordinary_audio_retained", 0, count["n"], [deleted.status, evidence.status_code]
    )


def run(driver, recorder, case_ids):
    from .config import BlockedExternalDependency

    def failed(cid, exc):
        recorder.record_case(
            cid,
            "NOT_RUN" if isinstance(exc, BlockedExternalDependency) else "FAIL",
            error=type(exc).__name__,
        )

    def record(cid, probe):
        try:
            result = probe()
            result.setdefault("detail", {})["profile"] = (
                "synthetic audio and speech adapter, disposable PostgreSQL"
            )
            recorder.record_case(cid, "PASS", **result)
            return True
        except Exception as exc:
            failed(cid, exc)
            return False

    login = credentials()
    try:
        t = Trade(driver, seller_login=login)
        local_app(t)
    except Exception as exc:
        for cid in case_ids:
            failed(cid, exc)
        return recorder.summarize()
    if record("H01", lambda: persistent(t, login)):
        record("H03", lambda: context(t))
        try:
            with speech(t) as (client, _):
                oid, url = commit_voice(t, client)
                record("H02", lambda: private_history(t, oid, url))
                record("H04", lambda: retention(t, client, url))
        except Exception as exc:
            for cid in ("H02", "H04"):
                failed(cid, exc)
    else:
        for cid in ("H02", "H03", "H04"):
            recorder.record_case(
                cid, "NOT_RUN", error="Missing prerequisite history fixture"
            )
    from . import live_voice

    probes = {"V03": live_voice.authorization, "V05": live_voice.failure, "V06": live_voice.concurrency}
    try:
        result = live_voice.observed(t, login)
    except Exception as exc:
        for cid in probes:
            failed(cid, exc)
    else:
        for cid, probe in probes.items():
            record(cid, lambda probe=probe: probe(result))
    from .live_media import media
    record("V04", lambda: media(t))
    for cid in case_ids:
        if cid.startswith("V") and cid not in probes and cid != "V04":
            recorder.record_case(
                cid,
                "NOT_RUN",
                error="Voice-specific challenge, device or human evidence required",
            )
    return recorder.summarize()
