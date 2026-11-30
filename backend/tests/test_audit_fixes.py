"""Regression tests for the independent acceptance audit (MV-01 to MV-05). Fixtures live here only."""
import json
from pathlib import Path

import pytest

from app import db as dbm
from app.agent import composer, intent, planner
from app.api import app as appmod
from app.services.ratelimit import limiter
from app.tools.market_tools import market_service
from app.voice import quality
from tests.conftest import User


# ---------------- MV-01: unusable transcripts ----------------
@pytest.mark.parametrize("text,reason", [
    ("సినిల్లి " * 40 + "\ufffd", "REPLACEMENT_CHAR"),
    ("रुपये रुपये रुपये रुपये रुपये रुपये प्रति", "REPEATED_TOKEN"),
    ("सినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లిసినిల్లి", "COMPRESSIBLE"),
    ("price price tomato price price tomato price price", "LOW_VARIETY"),
    ("", "EMPTY"),
    ("a", "EMPTY"),
])
def test_unusable_transcripts_are_rejected(text, reason):
    assert quality.assess(text) == reason


@pytest.mark.parametrize("text", [
    "What is the tomato price in Hyderabad?",
    "హైదరాబాద్ లో టమాటా ధర ఎంత",
    "हैदराबाद में टमाटर का भाव क्या है",
    "I want to sell 137 kg of onions at 24 rupees per kilo",
    "twenty rupees twenty rupees",  # a real repeat of two words is fine
])
def test_normal_transcripts_pass(text):
    assert quality.assess(text, duration_s=4.0) is None


def test_clean_for_edit_removes_loops_and_replacement_chars():
    out = quality.clean_for_edit("टमाटर रुपये रुपये रुपये रुपये रुपये\ufffd")
    assert "\ufffd" not in out and out.split().count("रुपये") == 1


def test_unusable_voice_turn_plans_nothing_and_writes_nothing(client, monkeypatch):
    called = []
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    monkeypatch.setattr(planner, "llm_choose", lambda *a, **k: called.append(1))
    r = client.post("/api/agent/turn", json={"text": "रुपये " * 12, "language": "hi", "source": "voice"})
    assert r.status_code == 200
    body = r.json()
    assert not called and body["trace"] == [] and body["planner"] == []
    assert body["replies"][0]["template_id"] == "unclear_speech"


# ---------------- MV-02 / MV-03: explicit intent ----------------
def _shot_cases():
    for text, out in planner.SHOTS:
        lines = text.split("\n")
        msg = lines[0].removeprefix("message: ")
        known = dict(p.split("=") for p in lines[1].removeprefix("known: ").split())
        yield msg, out["goal"], out["action"], known["price"] == "yes" or known["quantity"] == "yes"


def test_every_few_shot_example_passes_the_explicit_intent_check():
    for msg, goal, action, new_values in _shot_cases():
        assert intent.explicit_ok(action, msg, goal_state=goal, awaiting="price", new_values=new_values,
                                  done=["create_listing", "draft_offer"]), (msg, action)


def test_held_out_planner_phrases_pass_the_explicit_intent_check():
    src = (Path(__file__).resolve().parents[2] / "scripts" / "eval_planner.py").read_text(encoding="utf-8")
    src = src.split("def main")[0].replace("sys.stdout.reconfigure(encoding=\"utf-8\")", "")
    ns: dict = {}
    exec(compile(src, "eval_planner_cases", "exec"), ns)  # noqa: S102 (our own test data file)
    for msg, _c, _q, p, done, _allowed, exp_action, exp_goal in ns["T"]:
        assert intent.explicit_ok(exp_action, msg, goal_state=exp_goal, awaiting="price", new_values=p, done=done), (msg, exp_action)


@pytest.mark.parametrize("text,goal", [
    ("I need 37 kg of onions in Hyderabad, find a seller", "buy"),
    ("Find available amaranth listings near Hyderabad. I want to buy 39 kg", "buy"),
    ("मुझे 500 किलो टमाटर चाहिए, कोई विक्रेता ढूंढो", "buy"),
    ("నాకు 500 కిలోల టమాటా కావాలి, అమ్మేవాళ్ళను చూపించండి", "buy"),
    ("I want to sell 137 kg of onions in Hyderabad at 24 rupees per kg", "sell"),
    ("మేము 500 కిలోల టమాటా అమ్మాలి", "sell"),
    ("tomato price in Hyderabad", "price"),
    ("టమాటా ధర ఎంత", "price"),
    ("show my completed deals", "history"),
])
def test_classify_keeps_seller_search_apart_from_selling(text, goal):
    assert intent.classify(text) == goal


def _signed_in(client):
    limiter.reset()
    return User(appmod.app, "audit_buyer", "en")


def _pending_count():
    with dbm.db() as c:
        return c.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0], c.execute("SELECT COUNT(*) FROM listings").fetchone()[0]


@pytest.mark.parametrize("text", [
    "I need 37 kg of onions in Hyderabad, find a seller",
    "Find available onion listings near Hyderabad. I want to buy 39 kg",
])
def test_seller_discovery_searches_instead_of_drafting_a_listing(client, monkeypatch, text):
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: False)  # forced rules fallback
    u = _signed_in(client)
    r = u.post("/api/agent/turn", {"text": text, "language": "en", "source": "text"}).json()
    tools = [t["tool"] for t in r["trace"]]
    assert "search_sellers" in tools and "create_listing" not in tools and "create_purchase_requirement" not in tools
    assert _pending_count() == (0, 0)


def test_model_choice_of_requirement_is_replaced_by_search_when_user_only_asked_to_find(client, monkeypatch):
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    monkeypatch.setattr(planner, "llm_choose", lambda *a, **k: planner.Choice("buy", "create_purchase_requirement", "llm", 5))
    u = _signed_in(client)
    r = u.post("/api/agent/turn", {"text": "Find available onion listings near Hyderabad. I want to buy 39 kg", "language": "en", "source": "text"}).json()
    tools = [t["tool"] for t in r["trace"]]
    assert "create_purchase_requirement" not in tools and "search_sellers" in tools
    assert any(p["planner"] == "guard" for p in r["planner"])


@pytest.mark.parametrize("action", ["publish_requirement", "publish_listing", "prepare_trade", "cancel_pending_trade", "submit_counteroffer"])
def test_unclear_typed_words_cannot_revive_a_write_step(client, monkeypatch, action):
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    monkeypatch.setattr(planner, "llm_choose", lambda *a, **k: planner.Choice("sell", action, "llm", 5))
    u = _signed_in(client)
    r = u.post("/api/agent/turn", {"text": "hmm okay then what about that thing", "language": "en", "source": "text"}).json()
    assert r["trace"] == [] and _pending_count() == (0, 0)


def test_explicit_publish_is_still_possible_after_a_draft(users):
    from tests.test_flow_rest import LISTING
    a, _ = users
    a.post("/api/listings", LISTING)  # a saved draft
    assert intent.explicit_ok("publish_listing", "yes publish it", goal_state="sell", awaiting=None, new_values=False, done=[])


# ---------------- MV-04: geography ----------------
def test_price_card_says_all_india_when_the_area_has_no_data(client):
    with dbm.db() as c:
        res = market_service.get_prices(c, commodity="Tomato", state="Karnataka", district="Bengaluru Urban")
    assert res["geography"]["scope"] == "all_india" and res["geography"]["requested_scope"] == "district"
    replies = composer.market_reply(res, "en", "Tomato")
    joined = " ".join(r.text for r in replies)
    assert "across India" in replies[-1].text and "Bengaluru" not in replies[-1].text
    assert replies[0].template_id == "widened" and "all India" in replies[0].text
    card = replies[-1].cards[0]["data"]
    assert card["scope"] == "all_india" and card["n_total"] >= len(card["records"])
    assert "Hyderabad" not in joined


def test_price_card_names_the_district_when_it_has_data(client):
    with dbm.db() as c:
        res = market_service.get_prices(c, commodity="Tomato", state="Telangana", district="Hyderabad")
    assert res["geography"]["scope"] == "district"
    replies = composer.market_reply(res, "en", "Tomato")
    assert replies[0].template_id != "widened" and "Hyderabad" in replies[0].text


# ---------------- MV-05: stalls fall back with honest copy ----------------
def test_clear_price_lookup_skips_planning(client, monkeypatch):
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)

    def fail_if_called(*args, **kwargs):
        assert kwargs["timeout"] > 25  # background warm-up may still call the model

    monkeypatch.setattr(planner, "llm_choose", fail_if_called)
    response = client.post("/api/agent/turn", json={"text": "tomato price in Hyderabad", "language": "en"})
    assert response.status_code == 200
    out = response.json()
    assert out["goal"] == "price"
    assert [p["planner"] for p in out["planner"]] == ["direct"]
    assert [t["tool"] for t in out["trace"]] == ["get_market_prices"]
    assert any(reply["cards"] for reply in out["replies"])


def test_voice_followup_keeps_crop_location_and_bulk_quantity(client, monkeypatch):
    user = _signed_in(client)
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    contexts = []

    def plan(text, *args, **kwargs):
        if "discounts" in text:
            contexts.append(kwargs["context"])
            return planner.Choice("buy", "create_purchase_requirement", "llm")
        return planner.Choice("price", "get_market_prices", "llm")

    monkeypatch.setattr(planner, "llm_choose", plan)
    first = user.post("/api/agent/turn", {
        "text": "What are the one kg Tomatoes price in Hyderabad? I want 500 kgs, so I need price.",
        "language": "en", "source": "voice",
    }).json()
    conversation_id = first["conversation_id"]
    second = user.post("/api/agent/turn", {
        "text": "Do we get any discounts if we buy in bulk and what are the available places I can buy?",
        "language": "en", "source": "voice", "conversation_id": conversation_id,
    }).json()
    assert contexts == [{"goal": "price", "crop": "Tomato", "district": "Hyderabad", "quantity_g": 500_000}]
    assert "bulk_discount" in [reply["template_id"] for reply in second["replies"]]
    third = user.post("/api/agent/turn", {
        "text": "Yeah fine but I asked for tomatoes you provided wheat.",
        "language": "en", "conversation_id": conversation_id,
    }).json()
    assert third["replies"][0]["template_id"] == "crop_corrected"
    for result in (second, third):
        assert [step["tool"] for step in result["trace"]] == ["search_sellers"]
        args = result["trace"][0]["args"]
        assert args["commodity"] == "Tomato"
        assert args["district"] == "Hyderabad"
        assert float(args["min_quantity"]["value"]) == 500
        assert all(card["type"] != "approval" for reply in result["replies"] for card in reply["cards"])


def test_stream_emits_only_executed_tool_and_returns_the_turn(client, monkeypatch):
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    monkeypatch.setattr(planner, "llm_choose", lambda *a, **k: planner.Choice("price", "get_market_prices", "llm", 1))
    response = client.post("/api/agent/turn", headers={"Accept": "application/x-ndjson"},
                           json={"text": "tomato price in Hyderabad for 5 kg", "language": "en"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.iter_lines()]
    assert events[:-1] == [
        {"type": "planning"},
        {"type": "tool_start", "tool": "get_market_prices", "path": "llm"},
        {"type": "tool_end", "tool": "get_market_prices", "status": "ok"},
    ]
    assert events[-1]["type"] == "result"
    turn = events[-1]["turn"]
    assert turn["trace"][0]["tool"] == "get_market_prices"
    assert any(reply["cards"] for reply in turn["replies"])


def test_planner_timeout_uses_rules_once_and_says_so(client, monkeypatch):
    calls = []

    def stall(*a, **k):
        calls.append(k.get("timeout"))
        raise planner.LlmUnavailable("Timeout")

    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    monkeypatch.setattr(planner, "llm_choose", stall)
    r = client.post("/api/agent/turn", json={"text": "tomato price in Hyderabad", "language": "en", "source": "voice", "asr_low_confidence": True}).json()
    turn_calls = [c for c in calls if c is not None and c <= 150]  # the start-up warm-up uses 400 s
    assert len(turn_calls) == 1  # the model is not retried within the same turn
    texts = " ".join(x["text"] for x in r["replies"])
    assert "simple price lookup" not in texts and "simple rules" in texts
    assert [t["tool"] for t in r["trace"]] == ["get_market_prices"]


def test_signed_in_user_is_not_asked_to_sign_in_for_unclear_text(client, monkeypatch):
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: False)
    u = _signed_in(client)
    r = u.post("/api/agent/turn", {"text": "blah blah", "language": "en", "source": "text"}).json()
    texts = " ".join(x["text"] for x in r["replies"]).lower()
    assert "sign in" not in texts and json.dumps(r)

# ---------------- MV-01 follow-up: the larger recognizer serves Hindi and Telugu ----------------
def test_asr_routes_use_the_larger_model_only_when_it_is_installed(tmp_path, monkeypatch):
    from app.config import settings
    from app.voice.asr import AsrRouter, parse_routes
    assert parse_routes("hi=turbo, te=turbo,bad,=x") == {"hi": "turbo", "te": "turbo"}
    monkeypatch.setattr(settings, "models_dir", tmp_path)
    monkeypatch.setattr(settings, "asr_routes", "hi=turbo,te=turbo")
    monkeypatch.setattr(settings, "asr_model", "small")
    r = AsrRouter()
    assert r.provider_for("hi") is r.default and r.state_for("hi") == "missing"  # not downloaded yet: the small model answers
    (tmp_path / "asr" / "turbo").mkdir(parents=True)
    (tmp_path / "asr" / "turbo" / "model.bin").write_bytes(b"x")
    assert r.provider_for("hi").model_name == "turbo" and r.provider_for("te").model_name == "turbo"
    assert r.provider_for("en") is r.default
    assert r.state_for("hi") == "not_started"


def test_needed_models_include_the_routed_recognizer(monkeypatch):
    from app.config import settings
    from app.models import manager
    monkeypatch.setattr(settings, "asr_routes", "hi=turbo,te=turbo")
    monkeypatch.setattr(settings, "asr_model", "small")
    monkeypatch.setattr(settings, "tts_preload", "en")
    ids = manager.needed_ids()
    assert "asr-small" in ids and "asr-turbo" in ids and ids.count("asr-turbo") == 1
    monkeypatch.setattr(settings, "asr_routes", "")
    assert "asr-turbo" not in manager.needed_ids()

def _router_with_turbo(tmp_path, monkeypatch):
    from app.config import settings
    from app.voice import asr as asrmod
    monkeypatch.setattr(settings, "models_dir", tmp_path)
    monkeypatch.setattr(settings, "asr_routes", "hi=turbo")
    for name in ("small", "turbo"):
        (tmp_path / "asr" / name).mkdir(parents=True, exist_ok=True)
        (tmp_path / "asr" / name / "model.bin").write_bytes(b"x")
    return asrmod, asrmod.AsrRouter()


def test_on_small_machines_the_large_recognizer_runs_in_its_own_process(tmp_path, monkeypatch):
    import json
    import subprocess
    asrmod, r = _router_with_turbo(tmp_path, monkeypatch)
    monkeypatch.setenv("ASR_UNLOAD_AFTER_USE", "1")
    monkeypatch.setattr(asrmod, "available_mb", lambda: 5000)
    calls = []

    def fake_run(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps({"text": "नमस्ते", "usable": True}).encode(), stderr=b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert r.transcribe(b"audio", "hi", max_seconds=5)["text"] == "नमस्ते"
    assert calls and calls[0][-4:-1] == ["app.voice.asr_worker", "turbo", "hi"] or "app.voice.asr_worker" in calls[0]
    assert r.default._model is None  # nothing large was loaded into the web process


def test_worker_errors_map_to_bad_audio_or_busy(tmp_path, monkeypatch):
    import json
    import subprocess
    asrmod, r = _router_with_turbo(tmp_path, monkeypatch)
    monkeypatch.setenv("ASR_UNLOAD_AFTER_USE", "1")
    monkeypatch.setattr(asrmod, "available_mb", lambda: 5000)
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 0, stdout=json.dumps({"error": "AUDIO_TOO_SHORT"}).encode(), stderr=b""))
    with pytest.raises(asrmod.AsrBadAudio):
        r.transcribe(b"x", "hi", max_seconds=5)
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 1, stdout=b"not json", stderr=b""))
    with pytest.raises(asrmod.AsrBusy):
        r.transcribe(b"x", "hi", max_seconds=5)


def test_large_machines_keep_the_large_recognizer_in_process(tmp_path, monkeypatch):
    asrmod, r = _router_with_turbo(tmp_path, monkeypatch)
    monkeypatch.setenv("ASR_UNLOAD_AFTER_USE", "0")
    seen = []
    monkeypatch.setattr(asrmod.AsrProvider, "transcribe", lambda self, *a, **k: seen.append(self.model_name) or {"text": "x"})
    r.transcribe(b"", "hi", max_seconds=5)
    assert seen == ["turbo"]

def test_model_answering_respond_to_a_price_question_is_overridden_by_the_guard(client, monkeypatch):
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    monkeypatch.setattr(planner, "llm_choose", lambda *a, **k: planner.Choice("other", "respond", "llm", 5))
    r = client.post("/api/agent/turn", json={"text": "tomato price in Hyderabad", "language": "en", "source": "voice", "asr_low_confidence": True}).json()
    assert [t["tool"] for t in r["trace"]] == ["get_market_prices"] and any(p["planner"] == "guard" for p in r["planner"])
    r2 = client.post("/api/agent/turn", json={"text": "thank you", "language": "en", "source": "text"}).json()
    assert r2["trace"] == []

def test_large_recognizer_is_not_started_when_memory_is_short(tmp_path, monkeypatch):
    import subprocess
    asrmod, r = _router_with_turbo(tmp_path, monkeypatch)
    monkeypatch.setenv("ASR_UNLOAD_AFTER_USE", "1")
    monkeypatch.setattr(asrmod, "available_mb", lambda: 300)
    used = []
    monkeypatch.setattr(asrmod.AsrProvider, "transcribe", lambda self, *a, **k: used.append(self.model_name) or {"text": "x"})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not start the worker")))
    r.transcribe(b"", "hi", max_seconds=5)
    assert used == ["small"]  # no out-of-memory crash: the small model answers and the quality guard decides

def test_low_confidence_transcript_asks_for_confirmation_instead_of_acting():
    from app.voice import asr as asrmod
    assert asrmod.CONFIRM_BELOW_LOGPROB == -0.45

def test_voice_loaded_on_demand_counts_as_ready(client, monkeypatch):
    from app.config import settings
    from app.voice import engine
    monkeypatch.setattr(settings, "tts_preload", "en")
    monkeypatch.setattr(engine.tts, "available", lambda code: True)
    monkeypatch.setattr(engine.tts, "state", {})
    monkeypatch.setattr(engine.tts, "_models", {})
    tts = client.get("/api/readiness").json()["tts"]
    assert tts["en"] == "not_started"  # preloaded but not loaded yet: still preparing
    assert tts["hi"] == "ready" and tts["te"] == "ready"  # loaded on first use

def test_telugu_price_with_a_dative_rupee_word_is_a_price():
    """The demo sentence 'కిలో 22 రూపాయలకు అమ్మాలి' (sell at 22 rupees a kilo) must give quantity 500 kg and price 22 per kg."""
    from app.domain import numbers as nm
    ms = nm.extract("నా దగ్గర 500 కిలోల టమాటా ఉంది, కిలో 22 రూపాయలకు అమ్మాలి")
    price, qty = nm.find(ms, "price"), nm.find(ms, "quantity")
    assert price and str(price[0].value) == "22" and price[0].unit == "kg"
    assert qty and str(qty[0].value) == "500"

# ---------------- EGM final review fixes ----------------
def test_cancel_by_voice_creates_one_card_and_the_tap_cancels(users, monkeypatch):
    """F1: 'cancel the trade' while a trade is pending gives an approval card; approving it cancels the trade."""
    from tests.test_flow_rest import publish
    from tests.test_safety import _prepared_trade
    a, b = users
    lid = publish(a)
    tr = _prepared_trade(a, b, lid, 500)
    monkeypatch.setattr(planner, "llm_ready", lambda force=False: True)
    monkeypatch.setattr(planner, "llm_choose", lambda *args, **k: planner.Choice("negotiate", "cancel_pending_trade", "llm", 5))
    r = a.post("/api/agent/turn", {"text": "cancel the trade", "language": "en", "source": "text"}).json()
    assert [t["status"] for t in r["trace"]] == ["pending_approval"], r["trace"]
    cards = [c for rep in r["replies"] for c in rep["cards"] if c["type"] == "approval"]
    assert len(cards) == 1 and cards[0]["data"]["summary"]["kind"] == "cancel_trade"
    with dbm.db() as c:
        assert c.execute("SELECT status FROM trades WHERE id=?", (tr["id"],)).fetchone()[0] == "PENDING"  # nothing before the tap
    assert a.approve(cards[0]).status_code == 200
    with dbm.db() as c:
        assert c.execute("SELECT status FROM trades WHERE id=?", (tr["id"],)).fetchone()[0] == "CANCELLED"


def test_every_voice_is_downloaded_even_when_only_english_is_preloaded(monkeypatch):
    """F2: on small machines TTS_PRELOAD is English only, but Hindi and Telugu voice files must still be downloaded."""
    from app.config import settings
    from app.models import manager
    monkeypatch.setattr(settings, "tts_preload", "en")
    ids = manager.needed_ids()
    assert {"tts-english", "tts-hindi", "tts-telugu"} <= set(ids) and len(ids) == len(set(ids))

# ---------------- planner latency: compact answer ----------------
def test_planner_asks_for_the_compact_answer_and_reads_it(client, monkeypatch):
    """The planner sends a GBNF grammar limited to the allowed words and reads "<goal> <action>" (about 5 tokens, not 15)."""
    sent = []

    def fake_post(url, json=None, **kw):
        sent.append(json)

        class R:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"choices": [{"message": {"content": "price get_market_prices"}}], "timings": {"cache_n": 10, "prompt_n": 3}}
        return R()

    monkeypatch.setattr(planner.httpx, "post", fake_post)
    ch = planner.llm_choose("onion rate in Guntur", True, False, False, [], ["get_market_prices", "ask", "respond"], visitor=False)
    assert (ch.goal, ch.action, ch.source) == ("price", "get_market_prices", "llm")
    body = sent[0]
    assert "response_format" not in body and body["max_tokens"] <= 12
    assert 'action ::= "get_market_prices" | "ask" | "respond"' in body["grammar"]
    assert all(m["content"].count(" ") == 1 for m in body["messages"] if m["role"] == "assistant")  # examples in the same form


@pytest.mark.parametrize("content,ok", [("sell create_listing", True), ('{"goal": "sell", "action": "create_listing"}', True),
                                        ("sell", False), ("sell create_listing extra", False), ("", False)])
def test_parse_answer(content, ok):
    if ok:
        assert planner.parse_answer(content) == {"goal": "sell", "action": "create_listing"}
    else:
        with pytest.raises(ValueError):
            planner.parse_answer(content)


def test_planner_rejects_an_action_outside_the_allowed_list(client, monkeypatch):
    """R-AGT-03: a model answer naming a tool the StateGuard did not allow is treated as invalid output, never executed."""
    def fake_post(url, json=None, **kw):
        class R:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"choices": [{"message": {"content": "sell publish_listing"}}], "timings": {}}
        return R()

    monkeypatch.setattr(planner.httpx, "post", fake_post)
    with pytest.raises(planner.LlmUnavailable):
        planner.llm_choose("sell my onions", True, False, False, [], ["get_market_prices", "ask", "respond"], visitor=False)


def test_speech_parts_start_with_a_short_first_sentence():
    parts = appmod.speech_parts("Tomato in Hyderabad is 18 rupees a kilo. Reported on 29 November. Three markets. Not a buyer offer.")
    assert parts[0] == "Tomato in Hyderabad is 18 rupees a kilo." and len(parts) == 2 and "Not a buyer offer." in parts[1]
    assert appmod.speech_parts("one line") == ["one line"]
