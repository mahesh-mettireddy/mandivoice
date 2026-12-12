"""Real PostgreSQL and HTTP tests for owner-scoped Wishu dialogue."""

from datetime import timedelta
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from adapters import wishu_http
from adapters import wishu_store as store
from adapters.access import Sql, engine
from bootstrap.app import app
from intelligence.contracts import TranscriptResult, TurnRequest

ORIGIN = "http://127.0.0.1"


def client() -> TestClient:
    return TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 51000), headers={"Origin": ORIGIN})


def register(browser: TestClient) -> tuple[dict[str, str], dict]:
    login = {"username": "hist_" + uuid4().hex, "password": token_urlsafe(16)}
    response = browser.post(
        "/api/v1/auth/register",
        json={
            **login,
            "role": "SELLER",
            "language": "en",
            "display_name": "Synthetic History Fixture",
            "declared_locality": {
                "pin": "999999",
                "office_name": "Fictional Ward",
                "district": "Example District",
                "state": "Example State",
                "confirmed": True,
            },
        },
    )
    assert response.status_code == 200
    profile = response.json()
    browser.headers["X-CSRF-Token"] = profile["csrf"]
    return login, profile


@pytest.fixture(autouse=True)
def local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_SECURE", "0")
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setattr(wishu_http.gateway, "models", ())


def test_wishu_market_uses_same_dated_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MARKET_LIVE", "0")
    with client() as owner:
        _, profile = register(owner)
        crop = owner.get("/api/v1/commodities?query=tomato").json()["items"][0]
        direct = owner.get("/api/v1/market/references", params={
            "commodity_id":crop["id"], "locality_id":profile["locality_id"],
        }).json()
        answer = owner.post("/api/v1/wishu/turn", json={
            "client_turn_id":str(uuid4()), "modality":"TEXT", "text":"Tomato market price",
        })
        assert answer.status_code == 200
        card = answer.json()["cards"][0]
        assert card["kind"] == "MARKET"
        assert card["data"] == {**direct, "prices":direct["prices"][:3]}


def test_owner_search_cursor_replay_and_deletion() -> None:
    with client() as owner, client() as stranger:
        login, _p = register(owner)
        register(stranger)
        path = "/api/v1/wishu/turn"
        first = {"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "My produce orchard canary"}
        second = {"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "My offers melon canary"}
        first_response = owner.post(path, json=first)
        second_response = owner.post(path, json=second)
        assert first_response.status_code == second_response.status_code == 200
        assert owner.post(path, json=first).json() == first_response.json()
        assert owner.post(path, json={**first, "text": "new payload"}).status_code == 409
        history = "/api/v1/wishu/history"
        page = owner.get(history, params={"limit": 1}).json()
        assert page["items"][0]["original_text"] == second["text"]
        older = owner.get(history, params={"cursor": page["next_cursor"], "limit": 1}).json()
        assert older["items"][0]["original_text"] == first["text"]
        first_id = older["items"][0]["id"]
        assert stranger.get(history, params={"cursor": first_id}).status_code == 404
        assert stranger.get(history, params={"q": "orchard"}).json()["items"] == []
        assert stranger.delete(f"{history}/{first_id}").status_code == 404
        assert owner.post("/api/v1/auth/logout", json={}).status_code == 200

    # A different application client with a fresh authenticated session uses the persisted rows.
    with client() as restored:
        me = restored.post("/api/v1/auth/login", json=login)
        assert me.status_code == 200
        restored.headers["X-CSRF-Token"] = me.json()["csrf"]
        entry = restored.get(history, params={"q": "orchard"}).json()["items"][0]
        assert entry["original_text"] == first["text"]
        assert entry["response_text"] == first_response.json()["text"]
        removed = restored.delete(f"{history}/{entry['id']}")
        assert removed.status_code == 204, removed.text
        assert restored.get(history, params={"q": "orchard"}).json()["items"] == []
        assert restored.post(path, json=first).status_code == 410
        assert (
            restored.get(history, params={"q": "melon"}).json()["items"][0]["original_text"] == second["text"]
        )
        with engine.begin() as conn:
            row = Sql(conn).one(
                "SELECT request_hash,history_deleted_at,original_text,response_text,safe_result FROM turns WHERE id=:id",
                id=entry["id"],
            )
        assert row and row["request_hash"] and row["history_deleted_at"]
        assert row["original_text"] is None and row["response_text"] is None and row["safe_result"] is None


def test_audio_transcript_and_correction_have_distinct_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    class SyntheticSpeech:
        async def transcribe(self, audio, locale, deadline):
            return TranscriptResult(
                text="my crops", raw_text="  my crops ", provider="TEST_ONLY", mode="RECOGNIZED"
            )

    monkeypatch.setattr(wishu_http.gateway, "listeners", (SyntheticSpeech(),))
    audio_id = str(uuid4())
    with client() as owner, client() as stranger:
        register(owner)
        register(stranger)
        recognized = owner.post(
            "/api/v1/wishu/turn",
            data={"modality": "AUDIO", "client_turn_id": audio_id, "locale_hint": "en"},
            files={"audio": ("synthetic.webm", b"synthetic adapter test bytes", "audio/webm")},
        )
        assert recognized.status_code == 200, recognized.text
        assert recognized.json()["transcript"] == "my crops"
        correction = {
            "modality": "TEXT",
            "client_turn_id": str(uuid4()),
            "text": "My produce",
            "correction_of": audio_id,
        }
        assert stranger.post("/api/v1/wishu/turn", json=correction).status_code == 404
        assert owner.post("/api/v1/wishu/turn", json=correction).status_code == 200
        items = owner.get("/api/v1/wishu/history").json()["items"]
        assert (
            items[0]["corrected_text"] == "My produce"
            and items[0]["context_ref"]["correction_of"] == audio_id
        )
        assert items[1]["provider_transcript"] == "  my crops " and items[1]["corrected_text"] is None


def test_cancellation_expiry_and_secret_filter() -> None:
    with client() as owner:
        register(owner)
        invalid = {
            "modality": "TEXT",
            "client_turn_id": str(uuid4()),
            "text": "password=disposable-test-string",
        }
        assert owner.post("/api/v1/wishu/turn", json=invalid).status_code == 422
        assert owner.get("/api/v1/wishu/history").json()["items"] == []
        with engine.begin() as conn:
            u = Sql(conn)
            from adapters.identity_http import authenticate

            p = authenticate(u, owner.cookies.get("mv_session"))
            turn = TurnRequest(client_turn_id=uuid4(), modality="TEXT", text="cancel me")
            claimed = store.claim(u, p, turn, None)
            assert isinstance(claimed, store.Claim)
        cancelled = owner.post(f"/api/v1/wishu/turns/{turn.client_turn_id}/cancel", json={})
        assert cancelled.json()["outcome"] == "CANCELLED"
        with engine.begin() as conn:
            u = Sql(conn)
            assert store.generation_check(u, p, claimed).outcome == "CANCELLED"
            u.run(
                "UPDATE turns SET history_expires_at=:past WHERE id=:id",
                past=u.now() - timedelta(days=1),
                id=claimed.turn_id,
            )
        assert owner.get("/api/v1/wishu/history").json()["items"] == []
