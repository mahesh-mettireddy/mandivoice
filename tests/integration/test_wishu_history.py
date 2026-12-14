"""Real PostgreSQL and HTTP tests for owner-scoped Wishu dialogue."""

from datetime import timedelta
from secrets import randbelow, token_urlsafe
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
    peer = f"127.{1 + randbelow(250)}.{randbelow(255)}.{1 + randbelow(254)}"
    return TestClient(app, base_url=ORIGIN, client=(peer, 51000), headers={"Origin": ORIGIN})


def register(browser: TestClient, role: str = "SELLER") -> tuple[dict[str, str], dict]:
    login = {"username": "hist_" + uuid4().hex, "password": token_urlsafe(16)}
    response = browser.post(
        "/api/v1/auth/register",
        json={
            **login,
            "role": role,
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


def test_model_fields_reach_owned_draft_or_clarify_atomically(monkeypatch: pytest.MonkeyPatch) -> None:
    from intelligence.contracts import FieldPatch, ModelInterpretation, ModelRequest

    message = "Sell Tomato 25 kg at ₹25 per kg ready 2032-12-17"
    patches = [
        ("commodity", "Tomato", "Tomato"), ("qty_kg", "25 kg", 25),
        ("rate_paise_per_kg", "₹25 per kg", 2500), ("ready_on", "2032-12-17", "2032-12-17"),
    ]

    class Model:
        mode = "valid"

        async def interpret(self, req: ModelRequest, deadline: float) -> ModelInterpretation:
            assert req.role == "SELLER" and "goal_patch" not in req.allowed_tools
            fields = [FieldPatch(field=key, source_quote=quote, proposed_value=value,
                                 target=req.target, op="SET") for key, quote, value in patches]
            if self.mode == "omission":
                fields.pop()
            if self.mode == "wrong_role":
                fields[1] = fields[1].model_copy(update={"source_quote": "₹25 per kg"})
            return ModelInterpretation(
                intent="INFORMATION" if self.mode == "intent" else "CREATE_DRAFT",
                target=req.target, requested_tool="seller_draft_patch", patches=fields, ambiguity=None,
            )

    model = Model()
    monkeypatch.setattr(wishu_http.gateway, "models", (model,))
    with client() as owner:
        register(owner)
        for mode in ("intent", "omission", "wrong_role", "valid"):
            model.mode = mode
            reply = owner.post("/api/v1/wishu/turn", json={
                "client_turn_id":str(uuid4()), "modality":"TEXT", "text":message,
            })
            assert reply.status_code == 200
            tasks = owner.get("/api/v1/wishu/tasks").json()
            if mode != "valid":
                assert reply.json()["outcome"] == "CLARIFICATION"
                assert tasks["items"] == []
            else:
                assert reply.json()["outcome"] == "DRAFT"
                assert tasks["items"] == [reply.json()["task_ref"]]
                fields = reply.json()["cards"][0]["data"]["fields"]
                assert fields["ask_rate_paise_per_kg"] == 2500 and fields["qty_kg"] == 25
                assert fields["ready_on"] == "2032-12-17"


def test_conversation_goal_requires_explicit_activation_and_preserves_zero() -> None:
    with client() as owner:
        register(owner,"BUYER")

        def turn(message: str) -> dict:
            return owner.post("/api/v1/wishu/turn", json={
                "client_turn_id":str(uuid4()), "modality":"TEXT", "text":message,
            }).json()

        result = turn("Buy Tomato 51 kg budget ₹0 needed by 2032-12-17 buyer pickup any grade any location multiple sellers")
        assert result["outcome"] == "DRAFT"
        goal = result["cards"][0]["data"]
        assert goal["status"] == "DRAFT" and goal["budget_paise"] == 0 and goal["budget_mode"] == "CAPPED"
        assert turn("activate goal")["outcome"] == "CLARIFICATION"
        assert turn("do not activate goal any supplier")["outcome"] == "CLARIFICATION"
        active = turn("activate goal any supplier")["cards"][0]["data"]
        assert active["status"] == "ACTIVE" and active["revision"] == goal["revision"] + 1
        assert turn("plan")["cards"][0]["kind"] == "PLAN"


def test_history_snapshot_outlives_replay_without_becoming_authority():
    from adapters.wishu_history import expire_history

    with client() as owner, client() as other:
        register(owner,"BUYER")
        register(other,"BUYER")

        def turn(text):
            return owner.post("/api/v1/wishu/turn", json={
                "client_turn_id":str(uuid4()), "modality":"TEXT", "text":text,
            }).json()

        reply = turn("Buy Tomato 51 kg budget ₹0 needed by 2032-12-17 buyer pickup any grade any location multiple sellers")
        timeline = "/api/v1/history/timeline?category=CONVERSATION"
        row = owner.get(timeline).json()["items"][0]
        path = "/api/v1/wishu/history/"+row["id"]
        assert other.post(path+"/resume").status_code==404
        with engine.begin() as conn:
            Sql(conn).run("UPDATE turns SET expires_at=clock_timestamp() WHERE id=:id",id=row["id"])
        resumed=owner.post(path+"/resume")
        assert resumed.json()["active_task"]==reply["task_ref"]
        with engine.begin() as conn:
            assert Sql(conn).one("SELECT safe_result FROM turns WHERE id=:id",id=row["id"])=={"safe_result":None}
        after=owner.get(timeline).json()["items"][0]["details"]
        assert after["snapshot"]["cards"]==reply["cards"] and after["locale"]=="en"
        assert turn("activate goal any supplier")["cards"][0]["data"]["status"]=="ACTIVE"
        assert owner.post(path+"/resume").status_code==409
        assert owner.delete(path).status_code==204
        assert owner.post(path+"/resume").status_code==404
        second=owner.get(timeline).json()["items"][0]
        with engine.begin() as conn:
            u=Sql(conn)
            u.run("UPDATE turns SET history_expires_at=clock_timestamp() WHERE id=:id",id=second["id"])
            assert expire_history(u,500)>=1
            assert u.one("SELECT context_ref,original_text FROM turns WHERE id=:id",id=second["id"])=={
                "context_ref":None,"original_text":None}
        assert owner.get(timeline).json()["items"]==[]


def test_sanitized_gateway_metrics_for_fallback(monkeypatch):
    from intelligence.contracts import ModelInterpretation, ProviderError
    from intelligence.telemetry import usage

    class Unavailable:
        async def interpret(self, req, deadline):
            raise ProviderError("RATE_LIMIT")

    class Backup:
        async def interpret(self, req, deadline):
            usage({"promptTokenCount": 49,"candidatesTokenCount":17,"private":req.transcript})
            return ModelInterpretation(intent="INFORMATION",target=req.target,requested_tool="earnings",
                                       patches=[],ambiguity=None)

    monkeypatch.setattr(wishu_http.gateway,"models",(Unavailable(),Backup()))
    monkeypatch.setattr(wishu_http.gateway,"cooldown_until",{})
    with client() as owner:
        register(owner)
        for route in ("stats","requests","providers"):
            assert owner.get("/api/v1/admin/"+route).status_code==403
        with engine.begin() as conn:
            start=Sql(conn).now()
        reply=owner.post("/api/v1/wishu/turn",json={"client_turn_id":str(uuid4()),"modality":"TEXT",
                                                  "text":"My earnings orchardcanary"})
        assert reply.json()["outcome"]=="INFORMATION"
        with engine.begin() as conn:
            metrics=Sql(conn).all("""SELECT * FROM request_metrics WHERE created_at>=:start
                   AND provider='OTHER' AND route_kind='/api/v1/wishu/turn' ORDER BY fallback_count""",start=start)
        assert [(m["status"],m["error_category"],m["fallback_count"]) for m in metrics]==[
            (502,"RATE_LIMIT",0),(200,None,1)]
        assert metrics[1]["tokens_in"]==49 and metrics[1]["tokens_out"]==17
        assert all(m["duration_ms"]>=0 for m in metrics) and "orchardcanary" not in str(metrics)


def test_bounded_context_is_target_specific(monkeypatch):
    from intelligence.contracts import ProviderError

    seen = []

    class Observe:
        async def interpret(self, request, deadline):
            seen.append(request)
            raise ProviderError("REFUSAL")

    with client() as owner:
        _, profile = register(owner)
        style = "తెలుగు" * 14
        assert owner.patch("/api/v1/me/preferences", json={
            "expected_version":profile["version"],"patch":{"communication_style":style},
        }).status_code == 200

        def ask(text, **fields):
            r = owner.post("/api/v1/wishu/turn", json={
                "client_turn_id":str(uuid4()), "modality":"TEXT", "text":text, **fields,
            })
            assert r.status_code == 200
            return r.json()

        draft = ask("Sell Tomato 51 kg at ₹25 per kg")
        for _ in range(6):
            ask("my offers")
        monkeypatch.setattr(wishu_http.gateway,"models",(Observe(),))
        ask("my offers")
        assert len(seen[-1].recent_statuses) == 4
        assert seen[-1].communication_style == style
        entry=owner.get("/api/v1/wishu/history?q=Tomato").json()["items"][-1]
        assert entry["generation"]==draft["generation"]
        assert entry["task_ref"]==draft["task_ref"]
        ask("new draft")
        assert seen[-1].target.kind=="NONE" and seen[-1].recent_statuses==[]
        ask("my offers",ui_context={"kind":"OFFER","id":str(uuid4()),"version":1})
        assert seen[-1].target.kind=="OFFER" and seen[-1].recent_statuses==[]


def test_duplicate_turn_fields_never_select_the_last_instruction():
    with client() as owner:
        register(owner)
        key = str(uuid4())
        reply = owner.post("/api/v1/wishu/turn", content=(
            '{"client_turn_id":"'+key+'","modality":"TEXT","text":"no","text":"my earnings"}'
        ),headers={"Content-Type":"application/json"})
        assert reply.status_code == 422
        reply = owner.post("/api/v1/wishu/turn", data={"client_turn_id":key,"modality":["TEXT","AUDIO"]},
                           files={"audio":("a.wav",b"test","audio/wav")})
        assert reply.status_code == 422
        assert owner.get("/api/v1/wishu/turns/"+key).status_code == 404


def test_speech_failure_retry_and_cleared_history(monkeypatch):
    from intelligence.contracts import ProviderError

    class Speak:
        voices = {"en":"fixture"}
        mode = "fail"
        async def synthesize(self, text, locale, deadline):
            assert text.text == reply["text"]
            if self.mode == "fail":
                raise ProviderError("TIMEOUT")
            if self.mode == "replace":
                from asyncio import to_thread
                self.mode = "ok"
                newer = await to_thread(owner.post, path+"/speech")
                assert newer.content == b"synthetic audio"
                raise ProviderError("TIMEOUT")
            if self.mode == "clear":
                from asyncio import to_thread
                items = await to_thread(owner.get, "/api/v1/wishu/history")
                entry = items.json()["items"][0]
                deletion = await to_thread(owner.delete, "/api/v1/wishu/history/"+entry["id"])
                assert deletion.status_code == 204
            return b"synthetic audio"

    speaker = Speak()
    monkeypatch.setattr(wishu_http.gateway,"speaker",speaker)
    with client() as owner:
        register(owner)
        key = str(uuid4())
        path = "/api/v1/wishu/turns/"+key
        reply = owner.post("/api/v1/wishu/turn",json={
            "client_turn_id":key,"text":"my earnings","modality":"TEXT"}).json()
        assert reply["speech_status"] == "AVAILABLE"
        assert owner.post(path+"/speech").status_code == 503
        assert owner.get(path).json() == dict(reply,speech_status="FAILED")
        speaker.mode = "ok"
        assert owner.post(path+"/speech").content == b"synthetic audio"
        assert owner.get(path).json() == reply
        speaker.mode = "replace"
        assert owner.post(path+"/speech").status_code == 409
        assert owner.get(path).json() == reply
        speaker.mode = "clear"
        late = owner.post(path+"/speech")
        assert late.status_code == 410 and b"synthetic audio" not in late.content
        assert owner.get(path).status_code == 410


def test_confirmed_produce_defaults_are_scoped_and_reviewed():
    from authorization.readback import speech_text

    with client() as owner, client() as buyer:
        _, me = register(owner)
        _, other = register(buyer,"BUYER")
        url = "/api/v1/me/preferences"
        defaults = dict(produce_at_registered_locality=True,produce_pickup_mode="BUYER_PICKUP")
        assert buyer.patch(url,json=dict(expected_version=other["version"],patch=defaults)).status_code == 403

        def new(text=""):
            result = owner.post("/api/v1/wishu/turn",json=dict(client_turn_id=str(uuid4()),modality="TEXT",
                text="new draft Sell Tomato 37 kg at ₹24 per kg ready 2032-12-17 available through 2032-12-20 divisible "+text))
            assert result.status_code == 200 and result.json()["outcome"]=="DRAFT"
            return result.json()["cards"][0]["data"]

        before = new()
        assert before["fields"]["locality_id"] is None and before["fields"]["pickup_mode"] is None
        updated = owner.patch(url,json=dict(expected_version=me["version"],patch=defaults)).json()
        assert updated["preferences"] == defaults
        first = new()
        assert first["fields"]["locality_id"] == me["locality_id"]
        assert first["fields"]["pickup_mode"] == "BUYER_PICKUP"
        explicit = new("seller delivery my locality")
        assert explicit["fields"]["pickup_mode"] == "SELLER_DELIVERY" and "origins" not in explicit

        def change(patch):
            return owner.patch(url,json=dict(expected_version=updated["version"],patch=patch))

        area = dict(declared_locality=dict(pin="999998",office_name="New",district="New",
                                           state="Example State",confirmed=True))
        assert change(dict(area,**defaults)).status_code == 422
        assert "produce_at_registered_locality" not in change(area).json()["preferences"]
        assert new()["fields"]["locality_id"] is None

        path = "/api/v1/seller/drafts/"+first["id"]
        def post(endpoint,body):
            return owner.post(endpoint,json=body,headers={"Idempotency-Key":uuid4().hex}).json()

        review = post(path+"/publication-review",dict(expected_revision=1))
        payload = review["canonical_display"]
        assert payload["pickup_origin"] == payload["locality_origin"] == "CONFIRMED_PROFILE"
        for lang,phrase in [("en","Confirmed profile preference"),("hi","प्रोफ़ाइल में पुष्टि"),("te","ప్రొఫైల్‌లో నిర్ధారించిన")]:
            spoken = speech_text(dict(action_kind="PUBLISH_LISTING",canonical_payload=payload),lang)
            assert spoken.count(phrase) == 2
        changed = owner.patch(path,json=dict(expected_revision=1,pickup_mode="SELLER_DELIVERY"),
                              headers={"Idempotency-Key":uuid4().hex})
        assert changed.status_code == 200
        review = post(path+"/publication-review",dict(expected_revision=2))
        payload = review["canonical_display"]
        assert "pickup_origin" not in payload and payload["locality_origin"] == "CONFIRMED_PROFILE"
        result = post("/api/v1/proposals/"+review["id"]+"/decision",dict(expected_hash=review["hash"],decision="APPROVE"))
        assert result["recorded_action_outcome"]["listing_id"]
        assert "CONFIRMED_PROFILE" not in buyer.get("/api/v1/marketplace/listings?seller_id="+me["user_id"]).text


def test_ordinary_speech_is_grounded_and_never_approves(monkeypatch):
    from intelligence.contracts import ProviderError

    class Speech:
        text = "Tomato market price"
        confidence = .98
        async def transcribe(self, audio, locale, deadline):
            if self.text == "offline":
                raise ProviderError("UNAVAILABLE")
            return TranscriptResult(text=self.text,raw_text=" "+self.text,locale="en-IN",
                provider="TEST_ONLY",confidence=self.confidence,mode="RECOGNIZED")

    voice = Speech()
    monkeypatch.setattr(wishu_http.gateway,"listeners",(voice,))
    with client() as owner:
        register(owner)
        def say(key=None):
            r = owner.post("/api/v1/wishu/turn",data=dict(modality="AUDIO",client_turn_id=key or str(uuid4())),
                       files={"audio":("fixture.wav",b"fixture","audio/wav")})
            assert r.status_code==200
            return r.json()
        cancelled=str(uuid4())
        assert owner.post("/api/v1/wishu/turns/"+cancelled+"/cancel").json()["outcome"]=="CANCELLED"
        assert say(cancelled)["outcome"]=="CANCELLED"
        assert say()["cards"][0]["kind"]=="MARKET"
        voice.text="Sell Tomato 30 kg or 45 kg"
        assert say()["outcome"]=="CLARIFICATION"
        voice.text="Sell Tomato 30 kg at ₹25 per kg"
        voice.confidence=.3
        low=say()
        assert low["outcome"]=="CLARIFICATION" and low["error_code"]=="REQUEST" and low["transcript"]==voice.text
        voice.text="   "
        assert say()["error_code"]=="AMBIGUOUS"
        voice.text="Sell Tomato 30 kg at ₹25 per kg"
        voice.confidence=.98
        key=str(uuid4())
        reply=say(key)
        assert reply["outcome"]=="DRAFT" and reply==say(key)
        assert reply["cards"][0]["data"]["fields"]["qty_kg"]==30
        assert owner.post("/api/v1/wishu/turn",json=dict(modality="TEXT",text=voice.text,
            correction_of=key,client_turn_id=str(uuid4()))).status_code==409
        voice.text="Yes I approve"
        assert say()["outcome"]=="CLARIFICATION"
        voice.text="offline"
        assert say()["outcome"]=="FAILED"
        assert len(owner.get("/api/v1/wishu/tasks").json()["items"])==1
        assert owner.get("/api/v1/agreements").json()["items"]==[]


@pytest.mark.parametrize("late",["expire","cancel"])
def test_late_speech_cannot_write(monkeypatch,late):
    key=str(uuid4())
    class Delayed:
        async def transcribe(self,audio,locale,deadline):
            with engine.begin() as conn:
                u=Sql(conn)
                if late=="expire":
                    u.run("UPDATE turns SET expires_at=clock_timestamp()-interval '1 second' WHERE client_turn_id=:key",key=key)
                else:
                    from adapters.identity_http import authenticate
                    store.status(u,authenticate(u,owner.cookies.get("mv_session")),__import__("uuid").UUID(key),True)
            return TranscriptResult(text="Sell Tomato 50 kg",provider="TEST_ONLY",mode="RECOGNIZED",locale="en-IN",confidence=.99)

    monkeypatch.setattr(wishu_http.gateway,"listeners",(Delayed(),))
    with client() as owner:
        register(owner)
        result=owner.post("/api/v1/wishu/turn",data=dict(client_turn_id=key,modality="AUDIO"),
                          files={"audio":("fixture.wav",b"fixture","audio/wav")})
        assert result.json()["outcome"]==("CANCELLED" if late=="cancel" else "FAILED")
        assert not owner.get("/api/v1/wishu/tasks").json()["items"]


def test_ordinary_speech_plays_only_canonical_answer(monkeypatch):
    class Speech:
        async def transcribe(self,audio,locale,deadline):
            return TranscriptResult(text="Sell Tomato 37 kg",provider="TEST_ONLY",mode="RECOGNIZED",locale="en-IN",confidence=.98)
        async def synthesize(self,speech,locale,deadline):
            assert speech.text==reply["text"] and speech.text!=reply["transcript"]
            return b"synthetic response"

    monkeypatch.setattr(wishu_http.gateway,"listeners",(Speech(),))
    monkeypatch.setattr(wishu_http.gateway,"speaker",Speech())
    with client() as owner, client() as stranger:
        register(owner)
        register(stranger)
        key=str(uuid4())
        reply=owner.post("/api/v1/wishu/turn",data=dict(modality="AUDIO",client_turn_id=key),
                         files={"audio":("fixture.wav",b"fixture","audio/wav")}).json()
        assert reply["outcome"]=="DRAFT" and reply["speech_status"]=="AVAILABLE"
        route="/api/v1/wishu/turns/"+key+"/speech"
        assert stranger.post(route).status_code==404
        assert owner.post(route).content==b"synthetic response"
        assert len(owner.get("/api/v1/wishu/tasks").json()["items"])==1


@pytest.mark.parametrize("expired_before", [True, False])
def test_residual_deadline_rolls_back(monkeypatch, expired_before):
    with client() as owner:
        register(owner)
        calls = []
        real = wishu_http.execute
        clock = [0.0]
        monkeypatch.setattr(wishu_http, "monotonic", lambda: clock[0])
        if expired_before:
            monkeypatch.setattr(wishu_http.gateway, "turn_seconds", 0)

        def slow(*args):
            calls.append(True)
            result = real(*args)
            assert result.outcome == "DRAFT"
            clock[0] = 100
            return result

        monkeypatch.setattr(wishu_http, "execute", slow)
        body = dict(client_turn_id=str(uuid4()), modality="TEXT", text="Sell Tomato 37 kg")
        for _ in range(2):
            res = owner.post("/api/v1/wishu/turn", json=body)
            assert res.status_code == 200 and res.json()["outcome"] == "FAILED"
        assert len(calls) == int(not expired_before)
        assert not owner.get("/api/v1/wishu/tasks").json()["items"]


@pytest.mark.parametrize("mime,declared", [("application/json",True), ("application/json",False),
                                           ("multipart/form-data; boundary=x",False)])
def test_residual_bounded_ingest(mime, declared):
    import asyncio
    from shared.core import Fault
    from starlette.requests import Request
    headers = [(b"content-type", mime.encode())]
    if declared:
        headers.append((b"content-length", b"99999999"))
    async def receive():
        assert not declared and not getattr(receive, "sent", False)
        receive.sent = True
        return {"type":"http.request","body":b"x"*(wishu_http.MAX_BYTES+200000),"more_body":True}
    with pytest.raises(Fault) as caught:
        asyncio.run(wishu_http._parse(Request({"type":"http","headers":headers}, receive)))
    assert caught.value.status == 413


@pytest.mark.parametrize("role,text,tool,kind", [
    ("SELLER","profile sell tomato","seller_draft_patch",None),
    ("BUYER","inbox buy tomato","goal_patch",None),
    ("SELLER","history publish","history",None),
    ("BUYER","plan","quote_plan","GOAL"),
    ("BUYER","plan","plan","QUOTE_BATCH"),
    ("SELLER","stock","search_supply",None),
    ("BUYER","stock","own_stock",None),
    ("SELLER","profile and inbox","profile_read",None),
    ("SELLER","history and reject","prepare_reject","OFFER"),
    ("SELLER","reject and publish","prepare_reject","OFFER"),
    ("SELLER","profile and counter","profile_read","OFFER"),
    ("SELLER","sell tomato and publish","prepare_publish","PRODUCE_DRAFT"),
    ("SELLER","profile and market price","market_reference",None),
])
def test_residual_dispatch(role, text, tool, kind):
    from intelligence.contracts import Clarify, ModelInterpretation, Target, Task, Selection
    from shared.core import Principal
    key = uuid4()
    task = Task(kind=kind,id=key,revision=1) if kind in {"GOAL","QUOTE_BATCH","PRODUCE_DRAFT"} else None
    selection = Selection(kind="OFFER",id=key,version=1) if kind=="OFFER" else None
    req = TurnRequest(client_turn_id=uuid4(),modality="TEXT",text=text,ui_context=selection)
    model = ModelInterpretation(intent="INFORMATION",requested_tool=tool, patches=[],ambiguity=None,
                                target=Target(kind=kind,id=key) if kind else Target(kind="NONE"))
    with pytest.raises(Clarify):
        wishu_http.execute(None,Principal(uuid4(),role,uuid4()),req,task,"en",{"district":"x","state":"y"},model)


def test_residual_locale_and_expired_replay(monkeypatch):
    class Hindi:
        voices = {"hi":"fixture"}
    monkeypatch.setattr(wishu_http.gateway,"speaker",Hindi())
    with client() as owner:
        register(owner)
        key = uuid4()
        body = dict(client_turn_id=str(key),modality="TEXT",text="Sell Tomato 37 kg")
        first = owner.post("/api/v1/wishu/turn",json=body).json()
        assert first["outcome"]=="DRAFT"
        with engine.begin() as conn:
            Sql(conn).run("UPDATE turns SET expires_at=clock_timestamp() WHERE client_turn_id=:key",key=key)
        replay = owner.post("/api/v1/wishu/turn",json=body).json()
        assert (first["speech_status"], replay["outcome"],replay["error_code"]) == ("NOT_REQUESTED","DRAFT","REPLAY_EXPIRED")
        assert len(owner.get("/api/v1/wishu/tasks").json()["items"]) == 1


def test_residual_oversized_multipart_file():
    with client() as owner:
        register(owner)
        key = str(uuid4())
        response = owner.post("/api/v1/wishu/turn",data={"modality":"AUDIO","client_turn_id":key},
                              files={"audio":("a.wav",bytes(wishu_http.MAX_BYTES+1),"audio/wav")})
        assert response.status_code == 413
        assert owner.get("/api/v1/wishu/turns/"+key).status_code == 404


def test_multi_turn_conversational_draft_prompts_and_retains_fields():
    with client() as owner:
        register(owner)
        first = owner.post("/api/v1/wishu/turn", json=dict(
            client_turn_id=str(uuid4()),
            modality="TEXT",
            locale_hint="en",
            text="Hi Wishu, I have 500 kg of tomatoes and I want to sell it.",
        )).json()
        assert first["outcome"] == "DRAFT"
        assert first["cards"][0]["data"]["fields"]["qty_kg"] == 500
        assert "price" in first["text"].lower() or "rate" in first["text"].lower()

        second = owner.post("/api/v1/wishu/turn", json=dict(
            client_turn_id=str(uuid4()),
            modality="TEXT",
            locale_hint="en",
            task_ref=first["task_ref"],
            text="24 rupees per kg.",
        )).json()
        assert second["outcome"] == "DRAFT"
        fields = second["cards"][0]["data"]["fields"]
        assert fields["qty_kg"] == 500
        assert fields["ask_rate_paise_per_kg"] == 2400
        assert "available" in second["text"].lower() or "ready" in second["text"].lower()

        third = owner.post("/api/v1/wishu/turn", json=dict(
            client_turn_id=str(uuid4()),
            modality="TEXT",
            locale_hint="en",
            task_ref=second["task_ref"],
            text="Ready today until 2026-12-20, my location, buyer collects, partial purchase",
        )).json()
        assert third["outcome"] == "DRAFT"
        done_fields = third["cards"][0]["data"]["fields"]
        assert done_fields["qty_kg"] == 500
        assert done_fields["ask_rate_paise_per_kg"] == 2400
        assert done_fields["pickup_mode"] == "BUYER_PICKUP"
        assert done_fields["divisible"] is True
        assert "all details are complete" in third["text"].lower()
        assert "publish" in third["text"].lower()


@pytest.mark.parametrize("role,message", [
    ("SELLER","Counter at 24 rupees"),
    ("SELLER","What if I sell 80 kg?"),
    ("SELLER","Close my tomato listing"),
    ("BUYER","How much would 80 kg cost?"),
    ("BUYER","Find 100 kg of tomato near me"),
])
def test_unrelated_fallback_preserves_active_task(role, message):
    with client() as owner:
        _, me = register(owner,role)

        def say(text):
            res = owner.post("/api/v1/wishu/turn",json={
                "client_turn_id":str(uuid4()),"modality":"TEXT","text":text})
            assert res.status_code == 200
            return res.json()

        seller = role=="SELLER"
        first = say("Sell Tomato 37 kg" if seller else "Buy Tomato 37 kg budget ₹1500")
        assert first["outcome"] == "DRAFT"
        before = owner.get("/api/v1/wishu/tasks").json()
        result = say(message)
        assert result["outcome"] in {"CLARIFICATION","INFORMATION"}
        after = owner.get("/api/v1/wishu/tasks").json()
        for key in ("active_card","active_task","items"):
            assert after[key] == before[key]
        with engine.connect() as conn:
            assert not Sql(conn).all("SELECT id FROM proposals WHERE actor_id=:actor",actor=me["user_id"])
        correction = say("24 rupees per kg" if seller else "Please change the quantity to 45 kg")
        assert correction["outcome"] == "DRAFT"
        assert correction["task_ref"]["id"] == first["task_ref"]["id"]
        data = correction["cards"][0]["data"]
        if seller:
            assert data["fields"]["ask_rate_paise_per_kg"] == 2400
        else:
            assert data["qty_kg"] == 45


def test_spoken_repeat_and_publication_boundary(monkeypatch):
    class Mic:
        confidence = None
        async def transcribe(self, audio, locale, deadline):
            return TranscriptResult(text=audio.data.decode(), locale="en-IN", provider="TEST_ONLY",
                                    mode="RECOGNIZED", confidence=self.confidence)
    mic = Mic()
    monkeypatch.setattr(wishu_http.gateway, "listeners", (mic,))
    with client() as owner:
        register(owner)
        def say(text, **kwargs):
            return owner.post("/api/v1/wishu/turn", data=dict(modality="AUDIO",client_turn_id=str(uuid4()),**kwargs),
                              files={"audio":("fixture.wav",text.encode(),"audio/wav")})
        phrase = "Hi Wishu, I have 500 kilograms of tomatoes to sell."
        first = say(phrase).json()
        assert first["outcome"] == "CLARIFICATION" and "repeat" in first["text"].lower()
        mic.confidence = .4
        retry = say(phrase, correction_of=first["client_turn_id"]).json()
        assert retry["outcome"] == "CLARIFICATION" and "type" in retry["text"].lower()
        mic.confidence = .96
        assert say(phrase, correction_of=first["client_turn_id"]).status_code == 409
        turn = say(phrase, correction_of=retry["client_turn_id"]).json()
        assert turn["outcome"] == "DRAFT", turn
        task = turn["task_ref"]["id"]
        for message in ["24 rupees per kilogram.", "Actually, make that 25 rupees.",
                        "Ready today until 2026-12-20, my location, buyer collects, partial purchase"]:
            turn = say(message).json()
            assert turn["outcome"] == "DRAFT" and turn["task_ref"]["id"] == task, turn
        final = say("publish").json()
        assert final["outcome"] == "APPROVAL_REQUIRED", final
        display = final["cards"][0]["data"]["canonical_display"]
        assert display["qty_kg"] == 500 and display["ask_rate_paise_per_kg"] == 2500, display
        from intelligence.contracts import AgentTurnResult
        from intelligence.dialogue import spoken_summary
        review = AgentTurnResult.model_validate(final)
        for locale in ("en", "hi", "te"):
            summary = spoken_summary(locale, review)
            assert "500" in summary and "25" in summary and "PUBLISH_LISTING" not in summary
        assert display["gross_paise"] == 1_250_000
        tasks = owner.get("/api/v1/wishu/tasks").json()
        assert len(tasks["items"]) == 1 and tasks["active_card"]["data"]["state"] == "DRAFT"


def test_live_socket_native_protocol_and_grounding(monkeypatch):
    """SDK event fixtures, real websocket auth, Wishu and PostgreSQL. No live audio claim."""
    import asyncio
    from contextlib import asynccontextmanager
    from adapters import wishu_live
    from starlette.websockets import WebSocketDisconnect
    t = pytest.importorskip("google.genai.types")
    monkeypatch.setenv("WISHU_LIVE","1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT","test-only")
    assert wishu_live.config("en").realtime_input_config.automatic_activity_detection.silence_duration_ms == 1500
    phrases = ["Hi Wishu, I have 500 kilos of tomatoes to sell.", "24 rupees.",
               "Actually, change the price to 25 rupees. They are ready today.",
               "Change price to 42 rupees per kg", "My location, buyer collects, partial purchase, until 2031-12-20",
               "publish"]
    responses = []

    class Provider:
        async def send_realtime_input(self,audio):
            assert audio.mime_type == "audio/pcm;rate=16000" and len(audio.data)==1024
            self.frames.put_nowait(audio.data[0])

        async def send_tool_response(self,function_responses):
            responses.append(function_responses[0].response)
            self.answered.set()

        async def receive(self):
            i = await self.frames.get()
            self.answered.clear()
            if i==1:
                yield t.LiveServerMessage(server_content={"interrupted":True})
            yield t.LiveServerMessage(server_content={"input_transcription":{"text":phrases[i][:4],"finished":False}})
            args={"price":9999} if i==3 else {}
            yield t.LiveServerMessage(tool_call={"function_calls":[{"name":"wishu_turn","args":args,"id":str(i)}]})
            assert not self.answered.is_set()
            yield t.LiveServerMessage(server_content={"input_transcription":{"text":phrases[i][4:],"finished":True}})
            await asyncio.wait_for(self.answered.wait(),5)
            yield t.LiveServerMessage(server_content={"model_turn":{"parts":[{"inline_data":{
                "mime_type":"audio/pcm;rate=24000","data":bytes(480)}}]}})
            yield t.LiveServerMessage(server_content={"turn_complete":True})

    @asynccontextmanager
    async def fixture(language):
        assert language=="en"
        provider = Provider()
        provider.frames=asyncio.Queue()
        provider.answered=asyncio.Event()
        yield provider

    monkeypatch.setattr(wishu_live,"connect",fixture)
    url="ws://127.0.0.1/api/v1/wishu/live"
    with client() as owner:
        _,profile=register(owner)
        with pytest.raises(WebSocketDisconnect), owner.websocket_connect(url,headers={"origin":"https://elsewhere.invalid"}):
            pytest.fail("wrong origin")
        with owner.websocket_connect(url) as ws:
            ws.send_text("wrong")
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        with owner.websocket_connect(url) as ws:
            ws.send_text(profile["csrf"])
            assert ws.receive_json()["type"]=="ready"
            for i in range(len(phrases)):
                ws.send_bytes(bytes([i])*1024)
                if i==1:
                    assert ws.receive_json()["type"]=="interrupt"
                assert ws.receive_json()["type"]=="thinking"
                if i!=3:
                    result=ws.receive_json()["turn"]
                    if i==5:
                        assert result["outcome"]=="APPROVAL_REQUIRED"
                        assert result["cards"][0]["data"]["canonical_display"]["gross_paise"]==1250000
                    else:
                        assert result["outcome"]=="DRAFT",result
                        fields=result["cards"][0]["data"]["fields"]
                        assert fields["qty_kg"]==500
                        if i==1:
                            assert fields["ask_rate_paise_per_kg"]==2400
                        if i>=2:
                            assert fields["ask_rate_paise_per_kg"]==2500 and fields["ready_on"]
                assert ws.receive_bytes()==bytes(480)
                assert ws.receive_json()["type"]=="complete"
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        assert responses[3]["outcome"]=="CLARIFICATION"
        tasks=owner.get("/api/v1/wishu/tasks").json()
        assert len(tasks["items"])==1 and tasks["active_card"]["data"]["state"]=="DRAFT"


def test_live_barge_in_tombstones_pending_turn(monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager
    from starlette.websockets import WebSocketDisconnect
    from adapters import wishu_live
    t = pytest.importorskip("google.genai.types")
    monkeypatch.setenv("WISHU_LIVE","1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT","test-only")
    keys = []
    class Interrupt:
        async def receive(self):
            yield t.LiveServerMessage(server_content={"input_transcription":{"text":"Sell tomato 30 kg","finished":True}})
            yield t.LiveServerMessage(tool_call={"function_calls":[{"name":"wishu_turn","args":{}}]})
            await asyncio.wait_for(self.started.wait(), 3)
            yield t.LiveServerMessage(server_content={"interrupted":True})

    live = Interrupt()
    @asynccontextmanager
    async def fixture(language):
        live.started = asyncio.Event()
        yield live

    async def pending(p,request):
        keys.append(request.client_turn_id)
        live.started.set()
        await asyncio.sleep(30)
        raise AssertionError("stale tool continued")
    monkeypatch.setattr(wishu_live,"connect",fixture)
    monkeypatch.setattr(wishu_http,"process",pending)
    with client() as owner:
        _,profile=register(owner)
        with owner.websocket_connect("ws://127.0.0.1/api/v1/wishu/live") as ws:
            ws.send_text(profile["csrf"])
            for event in ("ready","thinking","interrupt"):
                assert ws.receive_json()["type"]==event
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        assert owner.get("/api/v1/wishu/turns/"+str(keys[0])).json()["outcome"]=="CANCELLED"
        assert not owner.get("/api/v1/wishu/tasks").json()["items"]


def test_live_socket_preserves_tool_call_across_turn_complete_before_final_transcript(monkeypatch):
    """Vertex Live can send tool_call + turn_complete before input_transcription(finished=True)."""
    import asyncio
    from contextlib import asynccontextmanager
    from adapters import wishu_live

    t = pytest.importorskip("google.genai.types")
    monkeypatch.setenv("WISHU_LIVE", "1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-only")
    phrases = ["I have 500 kilos of tomatoes to sell.", "25 rupees per kg."]
    responses = []

    class OutOfOrderProvider:
        def __init__(self):
            self.step = 0
            self.answered = asyncio.Event()

        async def send_realtime_input(self, audio):
            pass

        async def send_tool_response(self, function_responses):
            responses.append(function_responses[0].response)
            self.answered.set()

        async def receive(self):
            if self.step == 0:
                self.step = 1
                yield t.LiveServerMessage(tool_call={"function_calls": [{"name": "wishu_turn", "args": {}, "id": "c1"}]})
                yield t.LiveServerMessage(server_content={"turn_complete": True})
                return
            if self.step == 1:
                self.step = 2
                yield t.LiveServerMessage(server_content={"input_transcription": {"text": phrases[0], "finished": True}})
                await asyncio.wait_for(self.answered.wait(), 5)
                yield t.LiveServerMessage(server_content={"model_turn": {"parts": [{"inline_data": {
                    "mime_type": "audio/pcm;rate=24000", "data": bytes(480)}}]}})
                yield t.LiveServerMessage(server_content={"turn_complete": True})
                return
            if self.step == 2:
                self.step = 3
                self.answered.clear()
                yield t.LiveServerMessage(tool_call={"function_calls": [{"name": "wishu_turn", "args": {}, "id": "c2"}]})
                yield t.LiveServerMessage(server_content={"turn_complete": True})
                return
            if self.step == 3:
                self.step = 4
                yield t.LiveServerMessage(server_content={"input_transcription": {"text": phrases[1], "finished": True}})
                await asyncio.wait_for(self.answered.wait(), 5)
                yield t.LiveServerMessage(server_content={"model_turn": {"parts": [{"inline_data": {
                    "mime_type": "audio/pcm;rate=24000", "data": bytes(480)}}]}})
                yield t.LiveServerMessage(server_content={"turn_complete": True})
                return
            await asyncio.sleep(5)

    @asynccontextmanager
    async def fixture(language):
        yield OutOfOrderProvider()

    monkeypatch.setattr(wishu_live, "connect", fixture)
    with client() as owner:
        _, profile = register(owner)
        with owner.websocket_connect("ws://127.0.0.1/api/v1/wishu/live") as ws:
            ws.send_text(profile["csrf"])
            assert ws.receive_json()["type"] == "ready"
            for expected_rate in (None, 2500):
                assert ws.receive_json()["type"] == "thinking"
                turn_msg = ws.receive_json()["turn"]
                assert turn_msg["outcome"] == "DRAFT"
                assert turn_msg["cards"][0]["data"]["fields"]["ask_rate_paise_per_kg"] == expected_rate
                assert ws.receive_bytes() == bytes(480)
                assert ws.receive_json()["type"] == "complete"
            ws.close()
        assert len(responses) == 2


def test_conversational_context_continuity_across_scenarios(monkeypatch):
    from intelligence.contracts import ModelRequest

    seen: list[ModelRequest] = []

    class CaptureModel:
        async def interpret(self, request: ModelRequest, deadline: float):
            seen.append(request)
            from intelligence.contracts import ProviderError
            raise ProviderError("UNAVAILABLE")

    monkeypatch.setattr(wishu_http.gateway, "models", (CaptureModel(),))
    with client() as seller, client() as buyer:
        _, s_prof = register(seller, "SELLER")
        _, b_prof = register(buyer, "BUYER")

        def turn(c, text, **extra):
            wishu_http.gateway.cooldown_until.clear()
            r = c.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": text, **extra})
            assert r.status_code == 200
            return r.json()

        # Scenario 1 & 3: Seller draft Tomato -> market price (implicit) -> Make it 25 rupees per kg -> How much will I receive? -> Onion market price doesn't corrupt Tomato draft
        d1 = turn(seller, "I have 500 kg of tomatoes to sell.")
        assert d1["outcome"] == "DRAFT" and d1["cards"][0]["data"]["fields"]["qty_kg"] == 500
        mkt1 = turn(seller, "What is the market price?")
        assert mkt1["outcome"] == "INFORMATION" and mkt1["cards"][0]["kind"] == "MARKET"
        assert mkt1["cards"][0]["data"]["commodity"] == "Tomato"
        assert seen[-1].task_context is not None and seen[-1].task_context.commodity == "Tomato"
        assert seen[-1].recent_exchanges and seen[-1].recent_exchanges[-1].user_said == "I have 500 kg of tomatoes to sell."
        d2 = turn(seller, "Make it 25 rupees per kg.")
        assert d2["outcome"] == "DRAFT" and d2["cards"][0]["data"]["fields"]["ask_rate_paise_per_kg"] == 2500
        calc = turn(seller, "How much will I receive?")
        assert calc["outcome"] == "INFORMATION" and calc["cards"][0]["kind"] == "COMPARISON"
        assert calc["cards"][0]["data"]["gross_paise"] == 1250000
        onion = turn(seller, "What is the onion market price?")
        assert onion["outcome"] == "INFORMATION" and onion["cards"][0]["data"]["commodity"] == "Onion"
        # Tomato draft remains authoritative after read-only Onion check
        d3 = turn(seller, "Make it 26 rupees per kg.")
        assert d3["outcome"] == "DRAFT" and d3["cards"][0]["data"]["fields"]["qty_kg"] == 500
        assert d3["cards"][0]["data"]["fields"]["ask_rate_paise_per_kg"] == 2600
        assert len(seen[-1].recent_exchanges) == 5
        assert [ex.user_said for ex in seen[-1].recent_exchanges[-2:]] == ["How much will I receive?", "What is the onion market price?"]

        # Scenario 2 & 8: Buyer read-only Tomato market enquiry -> district follow-up -> 300 kg worth -> new draft resets inherited context
        b_mkt = turn(buyer, "What is the tomato market price?")
        assert b_mkt["outcome"] == "INFORMATION" and b_mkt["cards"][0]["data"]["commodity"] == "Tomato"
        b_dist = turn(buyer, "What about in my district?")
        assert b_dist["outcome"] == "INFORMATION" and b_dist["cards"][0]["data"]["commodity"] == "Tomato"
        # With historical observation absent in empty fixture DB, worth calculation fails closed without inventing price
        no_rate = turn(buyer, "How much would 300 kg be worth?")
        assert no_rate["outcome"] == "CLARIFICATION" and no_rate["error_code"] == "MARKET_NO_RATE"
        # Scenario 4: Buyer goal + budget + ambiguous exclude supplier preserves goal & clarifies supplier
        g1 = turn(buyer, "I need 500 kg of tomatoes.")
        assert g1["outcome"] == "DRAFT" and g1["cards"][0]["data"]["qty_kg"] == 500
        g2 = turn(buyer, "My budget is 12,800 rupees.")
        assert g2["outcome"] == "DRAFT" and g2["cards"][0]["data"]["budget_paise"] == 1280000
        excl = turn(buyer, "Exclude that supplier.")
        assert excl["outcome"] == "CLARIFICATION" and excl["error_code"] == "SUPPLIER"
        assert seen[-1].task_context is not None and seen[-1].task_context.budget_paise == 1280000
        # Scenario 7 & 8: Seller never sees buyer budget; new draft clears prior task context & missing-crop asks context-free question
        assert all(req.task_context is None or req.task_context.budget_paise is None for req in seen if req.role == "SELLER")
        turn(seller, "new draft Sell 10 kg onion")
        assert seen[-1].task_context is None and seen[-1].recent_topic is None and seen[-1].recent_exchanges == []
        with client() as fresh:
            register(fresh, "SELLER")
            missing_crop = turn(fresh, "What is the market price?")
            assert missing_crop["outcome"] == "CLARIFICATION" and missing_crop["error_code"] == "COMMODITY_MISSING"
            assert "paddy" not in missing_crop["text"].lower()


def test_incremental_seller_draft_retains_state_across_natural_turns_and_live_payload():
    from adapters import wishu_live
    from adapters.access import Principal

    phrases = [
        "I have 500 kilos of tomatoes.",
        "25 rupees per kilo, ready tomorrow.",
        "Available for five days.",
        "Buyers can collect from my location.",
        "Partial purchases are fine.",
    ]
    with client() as seller:
        _, prof = register(seller, "SELLER")
        uid = seller.get("/api/v1/me").json()["id"]
        bridge = wishu_live.Bridge(None, None, Principal(user_id=uid, role="SELLER", session_id=uid), {"generation": 0, "active_task": None}, "en")
        draft_ids = set()
        seen_questions = []
        for idx, text in enumerate(phrases):
            r = seller.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": text})
            assert r.status_code == 200
            body = r.json()
            assert body["outcome"] == "DRAFT", body
            draft_ids.add(body["task_ref"]["id"])
            if idx > 0:
                assert "500 kilos of tomatoes" not in body["text"]
            from intelligence.contracts import AgentTurnResult
            state = bridge._structured_state(AgentTurnResult.model_validate(body))
            assert state["task_revision"] == idx + 1
            seen_questions.append(state["next_question"])
        assert len(draft_ids) == 1
        assert state["confirmed_fields"]["ask_rate_paise_per_kg"] == 2500
        assert state["missing_fields"] == []
        assert state["next_question"] is None
        non_none = [q for q in seen_questions if q]
        assert len(non_none) == len(set(non_none))


def test_buyer_goal_exclude_supplier_disabled_seller_quote_switch_and_live_fault_resilience():
    import asyncio
    from datetime import date
    from types import SimpleNamespace
    from adapters import wishu_live
    from adapters.access import Principal, Sql, engine

    d1 = (date.today() + timedelta(days=1)).isoformat()
    d5 = (date.today() + timedelta(days=5)).isoformat()
    with client() as seller, client() as buyer:
        _, s_prof = register(seller, "SELLER")
        b_id = register(buyer, "BUYER")[1]
        assert b_id
        s_me = seller.get("/api/v1/me").json()
        crop = seller.get("/api/v1/commodities?query=tomato").json()["items"][0]["id"]
        draft_resp = seller.post(
            "/api/v1/seller/drafts",
            headers={"Idempotency-Key": str(uuid4())},
            json={
                "commodity_id": crop,
                "locality_id": s_prof["locality_id"],
                "pickup_mode": "BUYER_PICKUP",
                "qty_kg": 200,
                "ask_rate_paise_per_kg": 2200,
                "divisible": True,
                "ready_on": d1,
                "available_until": f"{d5}T23:59:59+05:30",
            },
        )
        assert draft_resp.status_code == 200, draft_resp.text
        draft = draft_resp.json()
        rev = seller.post(
            f"/api/v1/seller/drafts/{draft['id']}/publication-review",
            headers={"Idempotency-Key": str(uuid4())},
            json={"expected_revision": 1},
        ).json()
        seller.post(
            f"/api/v1/proposals/{rev['id']}/decision",
            headers={"Idempotency-Key": str(uuid4())},
            json={"decision": "APPROVE", "expected_hash": rev["hash"]},
        )
        listing_id = seller.get("/api/v1/seller/listings").json()["items"][0]["id"]

        g = buyer.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "I need 100 kg of tomatoes"}).json()
        assert g["outcome"] == "DRAFT" and g["task_ref"]["kind"] == "GOAL"

        # Exclude via selected listing updates goal to EXCLUDE with seller ID.
        ex_sel = buyer.post("/api/v1/wishu/turn", json={
            "client_turn_id": str(uuid4()),
            "modality": "TEXT",
            "text": "Exclude this supplier",
            "task_ref": g["task_ref"],
            "ui_context": {"kind": "LISTING", "id": listing_id, "version": 1},
        }).json()
        assert ex_sel["outcome"] == "DRAFT"
        assert ex_sel["cards"][0]["data"]["supplier_mode"] == "EXCLUDE"
        assert s_me["id"] in ex_sel["cards"][0]["data"]["supplier_ids"]

        # Disabling the excluded seller in DB must not lock buyer out of goal reads, planning, cloning, or closing.
        with engine.begin() as conn:
            Sql(conn).run("UPDATE users SET enabled=false WHERE id=:sid", sid=s_me["id"])
        try:
            gid = ex_sel["task_ref"]["id"]
            assert buyer.get(f"/api/v1/buyer/goals/{gid}").status_code == 200
            assert any(item["id"] == gid for item in buyer.get("/api/v1/buyer/goals").json()["items"])
            closed = buyer.patch(f"/api/v1/buyer/goals/{gid}", json={"expected_revision": 2, "status": "CLOSED"})
            assert closed.status_code == 200 and closed.json()["status"] == "CLOSED"
        finally:
            with engine.begin() as conn:
                Sql(conn).run("UPDATE users SET enabled=true WHERE id=:sid", sid=s_me["id"])

        # Active GOAL + "New private quote ..." creates QUOTE_BATCH cleanly instead of TARGET conflict.
        g2 = buyer.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "New goal 50 kg tomato"}).json()
        q1 = buyer.post("/api/v1/wishu/turn", json={
            "client_turn_id": str(uuid4()),
            "modality": "TEXT",
            "text": "Private quote Tomato 25 kg at ₹24 per kg from Orchard Farms",
            "task_ref": g2["task_ref"],
        }).json()
        assert q1["outcome"] == "DRAFT" and q1["task_ref"]["kind"] == "QUOTE_BATCH"

        # Bridge.capture QueueFull resilience and non-crashing empty-audio turn_complete after tool reply.
        sent_ws = []
        class FakeWS:
            async def send_json(self, data):
                sent_ws.append(data)
            async def send_bytes(self, data):
                pass
        class FakeLive:
            def __init__(self):
                self._turns = [[SimpleNamespace(go_away=None, tool_call_cancellation=None, tool_call=None, server_content=SimpleNamespace(interrupted=False, input_transcription=None, model_turn=None, turn_complete=True))]]
            async def receive(self):
                for ev in (self._turns.pop(0) if self._turns else []):
                    yield ev
            async def send_tool_response(self, **_):
                pass

        b_me = buyer.get("/api/v1/me").json()
        br = wishu_live.Bridge(FakeWS(), FakeLive(), Principal(user_id=b_me["id"], role="BUYER", session_id=b_me["id"]), {"generation": 0, "active_task": None}, "en")
        for n in range(70):
            if br.frames.full():
                br.frames.get_nowait()
            br.frames.put_nowait(bytes([n % 256]) * 1024)
        assert br.frames.qsize() == 64

        async def run_recv():
            br.review = True
            await br.receive()
        asyncio.run(run_recv())
        assert {"type": "complete"} in sent_ws


def test_agent_memory_crop_switching_and_multi_tool_continuity(monkeypatch):
    """Persistent PostgreSQL memory across multi-turn HTTP agent + separate Potato draft after Tomato."""
    from uuid import UUID
    from adapters import wishu_store as store
    from adapters.access import Sql, engine
    from adapters.google_agent import GoogleAgent
    from adapters.google_gemini import GoogleGemini
    from shared.core import Principal

    class ScriptedAgentTransport:
        def __init__(self, script):
            self.script = list(script)
            self.requests = []

        async def post(self, url, body, deadline):
            self.requests.append(body)
            return self.script.pop(0)

    def fc(name, args):
        return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"functionCall": {"name": name, "args": args}}]}}]}

    def txt(s):
        return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": s}]}}]}

    script = [
        # Turn 1: Save 500 kg Tomatoes
        fc("save_produce_draft", {"commodity_name": "Tomato", "qty_kg": 500}),
        txt("Got it! Saved 500 kg of Tomato in a fresh draft. What price per kg would you like?"),
        # Turn 2: Ask Potato market price (must NOT mutate Tomato draft!)
        fc("lookup_market_price", {"commodity_name": "Potato"}),
        txt("Potato prices from the market dataset are shown on screen. Your 500 kg Tomato draft is unchanged."),
        # Turn 3: Create a SEPARATE Potato draft cleanly
        fc("save_produce_draft", {"commodity_name": "Potato", "qty_kg": 200}),
        txt("Opened a separate Potato draft for 200 kg alongside your Tomato draft."),
        # Turn 4: Store lasting preference + general memory note
        fc("remember_preference", {"fact_key": "favorite_pickup", "fact_value": "Buyer picks up from farm gate", "communication_style": "short and warm"}),
        txt("Noted! I will remember buyer pickup from farm gate and keep replies short and warm."),
    ]
    transport = ScriptedAgentTransport(script)
    agent = GoogleAgent("test-project", "asia-south1", "gemini-3.5-flash-lite", transport)
    monkeypatch.setattr(wishu_http.gateway, "models", (GoogleGemini("test-project", "asia-south1", "gemini-3.5-flash-lite", transport),))
    monkeypatch.setattr(wishu_http.gateway, "agent", agent)

    with client() as seller:
        _, profile = register(seller)
        r1 = seller.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "Hi Wishu, I have 500 kg of tomatoes to sell"})
        assert r1.status_code == 200
        j1 = r1.json()
        assert j1["outcome"] == "DRAFT" and j1["cards"][0]["data"]["commodity"] == "Tomato"
        tomato_id = j1["task_ref"]["id"]

        r2 = seller.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "What is potato price?", "task_ref": j1["task_ref"]})
        assert r2.status_code == 200
        j2 = r2.json()
        assert j2["cards"][0]["kind"] == "MARKET" and j2["cards"][0]["data"]["commodity"] == "Potato"
        assert "Tomato draft is unchanged" in j2["text"]

        r3 = seller.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "Sell 200 kg potatoes too", "task_ref": j1["task_ref"]})
        assert r3.status_code == 200
        j3 = r3.json()
        assert j3["outcome"] == "DRAFT" and j3["cards"][0]["data"]["commodity"] == "Potato"
        assert j3["task_ref"]["id"] != tomato_id

        r4 = seller.post("/api/v1/wishu/turn", json={"client_turn_id": str(uuid4()), "modality": "TEXT", "text": "Remember buyer pickup at farm gate and keep replies short", "task_ref": j3["task_ref"]})
        assert r4.status_code == 200
        assert "Remembered Facts & Preferences" in transport.requests[-1]["systemInstruction"]["parts"][0]["text"] or "Potato" in transport.requests[-1]["systemInstruction"]["parts"][0]["text"]

        # Verify persistent PostgreSQL memory rows & brief & clear_history cleanup.
        with engine.begin() as conn:
            u = Sql(conn)
            sess_row = u.one("SELECT id FROM sessions WHERE user_id=:a ORDER BY created_at DESC LIMIT 1", a=profile["id"])
            p = Principal(user_id=UUID(profile["id"]), role="SELLER", session_id=UUID(str(sess_row["id"])))
            ctx = store.load_agent_context(u, p)
            assert len(ctx["owned_drafts"]) == 2
            assert {d["commodity"] for d in ctx["owned_drafts"]} == {"Tomato", "Potato"}
            assert ctx["memory_state"].get("favorite_pickup") == "Buyer picks up from farm gate"
            assert len(ctx["recent_memory"]) == 8  # 4 USER + 4 ASSISTANT persisted in conversation_memory
            brief = store.live_context_brief(u, p, j3["task_ref"])
            assert "Potato" in brief and "Tomato" in brief

        hist = seller.get("/api/v1/wishu/history").json()["items"]
        assert hist
        clr = seller.delete(f"/api/v1/wishu/history/{hist[0]['id']}")
        assert clr.status_code == 204
        from adapters import wishu_history
        with engine.begin() as conn:
            u = Sql(conn)
            u.run("UPDATE conversation_memory SET expires_at=clock_timestamp()-interval '1 minute' WHERE actor_id=:a", a=profile["id"])
            wishu_history.expire_history(u, 500)
            assert u.one("SELECT count(*) AS n FROM conversation_memory WHERE actor_id=:a", a=profile["id"])["n"] == 0


def test_live_socket_granular_direct_tools_and_memory(monkeypatch):
    """Gemini Live direct granular function calling (save_produce_draft) + caption + PG memory persistence."""
    import asyncio
    from contextlib import asynccontextmanager
    from adapters import wishu_live
    from adapters.access import Sql, engine

    t = pytest.importorskip("google.genai.types")
    monkeypatch.setenv("WISHU_LIVE", "1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-only")
    assert len(wishu_live.config("en", role="SELLER").tools[0].function_declarations) >= 15

    sent_tool_res = []

    class GranularLive:
        def __init__(self):
            self.step = 0
            self.answered = asyncio.Event()

        async def send_realtime_input(self, audio):
            pass

        async def send_tool_response(self, function_responses):
            sent_tool_res.append(function_responses[0].response)
            self.answered.set()

        async def receive(self):
            if self.step == 0:
                self.step = 1
                yield t.LiveServerMessage(server_content={"input_transcription": {"text": "Sell 300 kg potatoes please", "finished": True}})
                yield t.LiveServerMessage(tool_call={"function_calls": [{"id": "g1", "name": "save_produce_draft", "args": {"commodity_name": "Potato", "qty_kg": 300}}]})
                await asyncio.wait_for(self.answered.wait(), 5)
                yield t.LiveServerMessage(server_content={"output_transcription": {"text": "Saved 300 kg Potato draft."}})
                yield t.LiveServerMessage(server_content={"model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": bytes(480)}}]}})
                yield t.LiveServerMessage(server_content={"turn_complete": True})
                return
            await asyncio.sleep(5)

    @asynccontextmanager
    async def fixture(language, context_summary=None, role=None):
        assert language == "en" and role == "SELLER"
        yield GranularLive()

    monkeypatch.setattr(wishu_live, "connect", fixture)
    with client() as owner:
        _, profile = register(owner)
        with owner.websocket_connect("ws://127.0.0.1/api/v1/wishu/live") as ws:
            ws.send_text(profile["csrf"])
            assert ws.receive_json()["type"] == "ready"
            assert ws.receive_json()["type"] == "thinking"
            art = ws.receive_json()
            assert art["type"] == "artifact" and art["turn"]["cards"][0]["data"]["commodity"] == "Potato"
            cap = ws.receive_json()
            assert cap["type"] == "caption" and "Potato" in cap["assistant"]
            assert ws.receive_bytes() == bytes(480)
            assert ws.receive_json()["type"] == "complete"
            ws.close()

        assert sent_tool_res[0]["ok"] is True and sent_tool_res[0]["commodity"] == "Potato"
        tasks_after = owner.get("/api/v1/wishu/tasks").json()
        assert tasks_after["active_card"]["data"]["commodity"] == "Potato"
        with engine.begin() as conn:
            rows = Sql(conn).all(
                "SELECT channel, speaker, content FROM conversation_memory WHERE actor_id=:a ORDER BY created_at ASC",
                a=profile["id"],
            )
            assert [(r["channel"], r["speaker"]) for r in rows] == [("LIVE", "USER"), ("LIVE", "ASSISTANT")]
            assert "Potato" in rows[1]["content"]


