"""V04. Local Chromium encoder, real capture path and encrypted database evidence."""

import base64
import io
import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch
from uuid import uuid4
import wave

from .config import BlockedExternalDependency
from .history_voice_suite import assert_v04_evidence_bytea_and_mediarecorder_bounds
from .live_commerce import expect
from .live_history import challenge, speech
from .live_identity import observation
from .live_voice import fresh, capture
from .live_wishu import pcm


def recorded_clip():
    root = Path(__file__).resolve().parents[2] / "frontend"
    if not (root / "node_modules/playwright").is_dir() or not shutil.which("node"):
        raise BlockedExternalDependency(
            "RECORDER", "Install locked frontend tools and Chromium"
        )
    result = subprocess.run(
        ["node", "tests/recorder.mjs"],
        cwd=root,
        timeout=25,
        check=True,
        capture_output=True,
    )
    data = json.loads(result.stdout)
    return (
        base64.b64decode(data["base64"], validate=True),
        data["mime"],
        data["supported"],
    )


def media(t):
    from adapters import evidence
    from adapters.access import engine, Sql
    from adapters.identity_http import authenticate
    from shared.core import digest
    from psycopg.errors import CheckViolation

    clip, mime, supported = recorded_clip()
    oid, view = fresh(t)
    with speech(t) as (client, listener):
        # Resumed accounts may have more than one active session.
        with engine.connect() as conn:
            principal = authenticate(Sql(conn), client.cookies["mv_session"])
        path = "proposals/" + view["id"] + "/voice"
        declined = client.post(
            path + "/challenge",
            json={"expected_hash": view["hash"], "consent_to_record": False},
        )
        expect(declined.status_code == 422, "Challenge without consent")
        path, headers = challenge(client, view)
        headers["Content-Type"] = mime

        def bad(data, media_type):
            return capture(
                client,
                path,
                {**headers, "Content-Type": media_type, "Idempotency-Key": uuid4().hex},
                data,
            ).status_code

        too_big = bad(b"x" * (1024 * 1024 + 1), mime)
        too_long = bad(pcm(11), "audio/wav")
        truncated = bad(clip[:-1], mime)
        partial = bad(clip[: len(clip) // 2], mime)
        wrong = bad(clip, "text/plain")
        expect(
            [too_big, too_long, truncated, wrong] == [413, 422, 422, 422]
            and partial == 422
            and listener.calls == 0
            and t.one(
                "SELECT count(*) n FROM turns WHERE target_id=%s AND modality='VOICE_DECISION'",
                view["id"],
            )["n"]
            == 0
            and t.state(oid)["agreement_count"] == 0,
            "Invalid media reached capture",
        )
        # Even explicit approval language in ordinary transcription is inert.
        ordinary = str(uuid4())
        transcript = client.post(
            "wishu/turn",
            data=dict(modality="AUDIO", client_turn_id=ordinary),
            files={"audio": ("synthetic.webm", clip, mime)},
        )
        expect(
            transcript.status_code == 200
            and transcript.json().get("transcript") == "Yes I approve."
            and t.one(
                "SELECT voice_audio IS NULL AS temporary FROM turns WHERE actor_id=%s AND client_turn_id=%s",
                t.s["user_id"],
                ordinary,
            )["temporary"]
            and t.state(oid)["agreement_count"] == 0
            and listener.calls == 1,
            "Ordinary recording retained or used as authorization",
        )
        listen = listener.transcribe
        derivatives = []

        async def inspect(audio, *args):
            expect(
                audio.mime == "audio/wav" and audio.data != clip,
                "Missing temporary derivative",
            )
            with wave.open(io.BytesIO(audio.data)) as wav:
                derivatives.append(wav.getnframes() / wav.getframerate())
            return await listen(audio, *args)

        with patch.object(listener, "transcribe", inspect):
            result = capture(client, path, headers, clip)
        expect(
            result.status_code == 200
            and result.json()["recorded_action_outcome"]["status"] == "COMMITTED"
            and len(derivatives) == 1,
            "Synthetic decision failed",
        )
        row = t.one(
            """SELECT id,actor_id,target_id,voice_mime,voice_audio,voice_session_id,voice_sha256,voice_metadata,
                  corrected_text FROM turns WHERE voice_action_key=%s AND actor_id=%s""",
            headers["Idempotency-Key"],
            t.s["user_id"],
        )
        url = "voice/evidence/" + str(row["id"])
        info = client.get(url + "/details").json()
        stored = client.get(url)
        other = t.buyer.request("GET", "/api/v1/" + url)
        owner = row["actor_id"]
        meta = evidence.restore(
            owner, row["id"], "capture", row["voice_metadata"]["capture"]
        )
        expect(
            str(row["target_id"]) == meta["proposal_id"] == view["id"]
            and meta["challenge_sha256"] == digest(headers["X-Voice-Challenge"])
            and row["voice_session_id"] == principal.session_id
            and row["actor_id"] == principal.user_id
            and info["review"]["hash"] == view["hash"]
            and info["review"]["canonical_display"] == view["canonical_display"]
            and info["provider_transcript"] == " Yes I approve. "
            and info["recognized_text"] == "Yes I approve."
            and row["corrected_text"] is None
            and info["verified"]
            and info["consent_at"] <= info["captured_at"]
            and info["mime"] == mime.split(";")[0]
            and row["voice_audio"] != clip
            and stored.status_code == 200,
            "Lost evidence binding",
        )
        immutable = False
        with t.connect() as conn:
            try:
                conn.execute(
                    "UPDATE turns SET voice_metadata='{}'::jsonb WHERE id=%s",
                    (row["id"],),
                )
            except CheckViolation as exc:
                immutable = "Immutable voice evidence" in str(exc)
            finally:
                conn.rollback()
        expect(
            immutable and client.get(url).content == clip, "Terminal evidence changed"
        )
        record = dict(
            recording_consent_explicit=bool(info["consent_at"]),
            duration_s=derivatives[0],
            mime_type=row["voice_mime"],
            audio_sha256=row["voice_sha256"],
            original_provider_transcript=info["provider_transcript"],
            corrected_transcript=row["corrected_text"],
            original_bytes_mutated=stored.content != clip,
            proposal_id=meta["proposal_id"],
            terms_version=info["review"]["expected_versions"]["terms"],
            terms_hash=info["review"]["hash"],
            actor_id=owner,
            session_ref=row["voice_session_id"],
            challenge_id=meta["challenge_sha256"],
            prompt_snapshot=info["review"],
            outcome=info["outcome"],
            terminal_metadata_immutable=immutable,
        )
        assert_v04_evidence_bytea_and_mediarecorder_bounds(
            record,
            original_audio_bytes=clip,
            cross_account_get_status=other.status,
            recorder_negotiated_mime=mime.split(";")[0],
            supported_recorder_mimes=[m.split(";")[0] for m in supported],
            over_limit_confirmation_status=too_big,
            truncated_or_bad_mime_status=truncated,
            temporary_transcode_used=True,
            original_bytes_preserved_after_transcode=stored.content == clip,
            ordinary_audio_duration_s=derivatives[0],
            ordinary_audio_bytes=len(clip),
        )
        obs = observation(
            "authenticated_recording_bytes",
            len(clip),
            len(stored.content),
            [
                declined.status_code,
                too_big,
                too_long,
                truncated,
                wrong,
                result.status_code,
                stored.status_code,
                other.status,
            ],
        )
        obs["detail"] = {
            "mime": mime,
            "seconds": derivatives[0],
            "encoder": "Chromium MediaRecorder with synthetic tone",
        }
        return obs
