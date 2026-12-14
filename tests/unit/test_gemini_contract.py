"""Gemini request/response contract with synthetic results and no network."""

from time import monotonic
from typing import Any

import pytest

from adapters.google_gemini import GoogleGemini
from intelligence.contracts import ModelInterpretation, ModelRequest, ProviderError, Target
from intelligence.numbers import mentions, validate_interpretation


class Stub:
    def __init__(self, response: dict[str, Any]):
        self.response = response
        self.last: tuple[str, dict[str, Any]] | None = None

    async def post(self, url: str, body: dict[str, Any], deadline: float) -> dict[str, Any]:
        self.last = (url, body)
        return self.response


REQUEST = ModelRequest(
    role="SELLER",
    allowed_tools=["own_stock"],
    locale="en",
    transcript="Show my produce",
    target=Target(kind="NONE"),
)
ANSWER = ModelInterpretation(
    intent="INFORMATION", target=REQUEST.target, requested_tool="own_stock", patches=[], ambiguity=None
)


@pytest.mark.asyncio
async def test_structured_request_does_not_send_unverified_thinking_settings() -> None:
    transport = Stub(
        {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": ANSWER.model_dump_json()}]}}]}
    )
    model = GoogleGemini("test-project", "global", "gemini-test-model", transport)
    result = await model.interpret(REQUEST, monotonic() + 2)
    validate_interpretation(REQUEST, result, mentions(REQUEST.transcript))
    assert result == ANSWER
    assert transport.last is not None
    endpoint, request = transport.last
    assert endpoint.startswith("https://aiplatform.googleapis.com/v1/projects/test-project")
    generation = request["generationConfig"]
    assert generation["responseMimeType"] == "application/json"
    assert generation["responseJsonSchema"] == ModelInterpretation.model_json_schema()
    assert "thinkingConfig" not in generation


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "REFUSAL"),
        ({"candidates": [{"finishReason": "SAFETY"}]}, "REFUSAL"),
        ({"candidates": [{"finishReason": "MAX_TOKENS"}]}, "INVALID_SCHEMA"),
        (
            {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not JSON"}]}}]},
            "INVALID_SCHEMA",
        ),
    ],
)
async def test_refused_incomplete_or_invalid_responses_fail_closed(
    response: dict[str, Any], expected: str
) -> None:
    with pytest.raises(ProviderError, match=expected):
        await GoogleGemini("test-project", "global", "gemini-test-model", Stub(response)).interpret(
            REQUEST, monotonic() + 2
        )


def test_registry_is_exhaustive_and_unimplemented_tools_are_never_offered() -> None:
    from typing import get_args
    from intelligence.contracts import REGISTRY, ROLE_TOOLS, PENDING_TOOLS, Tool, Clarify

    assert set(get_args(Tool)) == set.union(*(set(names) for names in ROLE_TOOLS.values()))
    for role, tools in REGISTRY.items():
        assert tools.isdisjoint(PENDING_TOOLS)
        request = REQUEST.model_copy(update={"role": role, "allowed_tools": sorted(tools)})
        for name in set(get_args(Tool)) - tools:
            with pytest.raises(Clarify):
                validate_interpretation(request, ANSWER.model_copy(update={"requested_tool": name}), [])


@pytest.mark.parametrize("text", ["2026-02-29", "2026-02-17-20", "-20 kg", "25–30 kg", "not 20 kg"])
def test_bad_date_range_and_negation_never_form_terms(text: str) -> None:
    from intelligence.contracts import Clarify

    with pytest.raises(Clarify):
        mentions(text)


def test_exact_roles_after_iso_calendar_span() -> None:
    text = "Ready 2028-02-29 sell २५ kg at ₹२५ per kg"
    assert [(n.field, n.value, text[n.start:n.end]) for n in mentions(text)] == [
        ("qty_kg", 25, "२५"), ("rate_paise_per_kg", 2500, "२५")
    ]


def test_verified_fields_corroborates_seller_available_until_iso_quote() -> None:
    from datetime import date
    from uuid import uuid4
    from intelligence.contracts import FieldPatch
    from intelligence.tools import fields_for, verified_fields

    today = date(2026, 12, 13)
    cid = uuid4()
    lid = uuid4()
    profile = {"locality_id": lid}
    text = "i want to sell 300 kg tomato at 24 rupees per kg ready 2026-12-12 available through 2026-12-18"
    fields = fields_for(text, True, profile, today)
    fields["commodity_id"] = cid
    interp = ModelInterpretation(
        intent="CREATE_DRAFT",
        target=Target(kind="NONE"),
        requested_tool="seller_draft_patch",
        ambiguity=None,
        patches=[
            FieldPatch(field="commodity", op="SET", source_quote="tomato", target=Target(kind="NONE"), proposed_value="tomato"),
            FieldPatch(field="qty_kg", op="SET", source_quote="300", target=Target(kind="NONE"), proposed_value=300),
            FieldPatch(field="rate_paise_per_kg", op="SET", source_quote="24", target=Target(kind="NONE"), proposed_value=2400),
            FieldPatch(field="ready_on", op="SET", source_quote="2026-12-12", target=Target(kind="NONE"), proposed_value="2026-12-12"),
            FieldPatch(field="available_until", op="SET", source_quote="2026-12-18", target=Target(kind="NONE"), proposed_value="2026-12-18"),
        ],
    )
    resolved = verified_fields(interp, fields, True, [("tomato", cid)], profile, today)
    assert resolved["available_until"] == fields["available_until"]


@pytest.mark.parametrize("text", ["₹21.000 per kg", "budget ₹21.001", "budget ₹0.000",
                                  "खर्च ₹२५.०००", "ధర ₹౧.౦౦౦ per kg"])
def test_excess_rupee_precision_requires_clarification(text: str) -> None:
    from intelligence.contracts import Clarify

    with pytest.raises(Clarify):
        mentions(text, comparison=True)


def test_decimal_quantity_precision_is_independent_of_rupee_precision() -> None:
    assert [(n.field,n.value) for n in mentions("0.001 tonne at ₹21.50 per kg")] == [
        ("qty_kg", 1), ("rate_paise_per_kg", 2150)
    ]


def test_greeting_sell_utterance_and_active_draft_rate_followup() -> None:
    from uuid import uuid4
    from intelligence.contracts import FieldPatch

    text = "Hi Wishu, I have 500 kg of tomatoes and I want to sell it."
    extracted = mentions(text)
    assert [(n.field, n.value) for n in extracted] == [("qty_kg", 500)]
    draft_id = uuid4()
    fresh_req = ModelRequest(
        role="SELLER",
        allowed_tools=["seller_draft_patch"],
        locale="en",
        transcript=text,
        target=Target(kind="NONE"),
    )
    fresh_interp = ModelInterpretation(
        intent="CREATE_DRAFT",
        target=Target(kind="NONE"),
        requested_tool="seller_draft_patch",
        ambiguity=None,
        patches=[
            FieldPatch(field="commodity", op="SET", source_quote="tomatoes", target=Target(kind="NONE"), proposed_value="tomatoes"),
            FieldPatch(field="qty_kg", op="SET", source_quote="500 kg", target=Target(kind="NONE"), proposed_value=500),
        ],
    )
    validate_interpretation(fresh_req, fresh_interp, extracted)

    followup_text = "24 rupees per kg."
    followup_req = ModelRequest(
        role="SELLER",
        allowed_tools=["seller_draft_patch"],
        locale="en",
        transcript=followup_text,
        target=Target(kind="PRODUCE_DRAFT", id=draft_id),
    )
    followup_interp = ModelInterpretation(
        intent="PATCH_DRAFT",
        target=Target(kind="PRODUCE_DRAFT", id=draft_id),
        requested_tool="seller_draft_patch",
        ambiguity=None,
        patches=[
            FieldPatch(
                field="rate_paise_per_kg",
                op="SET",
                source_quote="24 rupees per kg.",
                target=Target(kind="PRODUCE_DRAFT", id=draft_id),
                proposed_value=2400,
            ),
        ],
    )
    validate_interpretation(followup_req, followup_interp, mentions(followup_text))


def test_read_only_information_queries_allow_conversational_about_and_compare() -> None:
    from intelligence.contracts import DiscussionTopic, TurnExchange
    from intelligence.numbers import grounded_mentions

    district_req = ModelRequest(
        role="BUYER",
        allowed_tools=["market_reference", "compare_expenses"],
        locale="en",
        transcript="What about in my district?",
        target=Target(kind="NONE"),
        recent_topic=DiscussionTopic(outcome="INFORMATION", intent="market_reference", commodity="Tomato"),
        recent_exchanges=[
            TurnExchange(
                locale="en",
                outcome="INFORMATION",
                user_said="What is the tomato market price?",
                assistant_said="Reported wholesale price: Tomato ₹18/kg.",
                commodity="Tomato",
            )
        ],
    )
    district_interp = ModelInterpretation(
        intent="INFORMATION", target=Target(kind="NONE"), requested_tool="market_reference", patches=[], ambiguity=None
    )
    validate_interpretation(
        district_req, district_interp, grounded_mentions(district_req.transcript, district_interp)
    )

    worth_req = district_req.model_copy(update={"transcript": "How much would 300 kg be worth?"})
    worth_interp = district_interp.model_copy(update={"requested_tool": "compare_expenses"})
    validate_interpretation(
        worth_req, worth_interp, grounded_mentions(worth_req.transcript, worth_interp)
    )


def test_verified_fields_accepts_iso_date_for_prefixed_ready_and_needed_quotes() -> None:
    from datetime import date, timedelta
    from uuid import UUID
    from intelligence.contracts import FieldPatch
    from intelligence.tools import fields_for, verified_fields

    today = date.today()
    d1 = (today + timedelta(days=1)).isoformat()
    d4 = (today + timedelta(days=4)).isoformat()
    txt = f"ready {d1} available through {d4}"
    tid = Target(kind="PRODUCE_DRAFT", id=UUID("00000000-0000-0000-0000-000000000001"))
    interp = ModelInterpretation(
        intent="PATCH_DRAFT",
        target=tid,
        requested_tool="seller_draft_patch",
        ambiguity=None,
        patches=[
            FieldPatch(field="ready_on", op="SET", source_quote=f"ready {d1}", target=tid, proposed_value=d1),
            FieldPatch(field="available_until", op="SET", source_quote=f"available through {d4}", target=tid, proposed_value=d4),
        ],
    )
    req = ModelRequest(role="SELLER", allowed_tools=["seller_draft_patch"], locale="en", transcript=txt, target=tid)
    validate_interpretation(req, interp, mentions(txt))
    fields = fields_for(txt, True, {}, today)
    resolved = verified_fields(interp, fields, True, [], {}, today)
    assert resolved["ready_on"].isoformat() == d1
    assert resolved["available_until"].date().isoformat() == d4


def test_natural_dates_durations_and_incremental_seller_prompt() -> None:
    from datetime import date, timedelta
    from intelligence.dialogue import extract, seller_prompt

    today = date(2026, 12, 13)
    ex_dur = extract("Available for five days.", today)
    assert ex_dur.duration_days == 5 and ex_dur.values == {}

    ex_dec = extract("Until December 20.", today)
    assert ex_dec.available_until == date(2026, 12, 20) and ex_dec.values == {}

    record = {
        "commodity": "Tomato",
        "fields": {
            "commodity_id": "1",
            "qty_kg": 500,
            "ask_rate_paise_per_kg": 2500,
            "ready_on": (today + timedelta(days=1)).isoformat(),
        },
    }
    msg = seller_prompt("en", record, "Through what date is this available?", updated_fields={"ask_rate_paise_per_kg", "ready_on"})
    assert "Noted 25 rupees per kilo." in msg
    assert "500 kilos" not in msg
    assert msg.endswith("Through what date is this available?")


def test_verified_fields_accepts_coupled_pickup_and_locality_quote() -> None:
    from datetime import date
    from uuid import uuid4
    from intelligence.contracts import FieldPatch, ModelInterpretation, Target
    from intelligence.tools import fields_for, verified_fields

    today = date(2026, 12, 13)
    lid = uuid4()
    tid = uuid4()
    profile = {"locality_id": lid, "preferences": {}}
    utt = "खरीदार मेरे स्थान से ले सकते हैं।"
    fields = fields_for(utt, True, profile, today)
    assert fields == {"pickup_mode": "BUYER_PICKUP", "locality_id": lid}
    interp = ModelInterpretation(
        intent="PATCH_DRAFT",
        target=Target(kind="PRODUCE_DRAFT", id=tid),
        patches=[
            FieldPatch(
                field="pickup_mode",
                op="SET",
                source_quote=utt,
                target=Target(kind="PRODUCE_DRAFT", id=tid),
                proposed_value=utt,
            )
        ],
        requested_tool="seller_draft_patch",
        ambiguity=None,
    )
    resolved = verified_fields(interp, fields, True, [], profile, today)
    assert resolved == {"pickup_mode": "BUYER_PICKUP", "locality_id": lid}

    utt_split = "can collect from my location."
    fields_split = fields_for(utt_split, True, profile, today)
    interp_split = ModelInterpretation(
        intent="PATCH_DRAFT",
        target=Target(kind="PRODUCE_DRAFT", id=tid),
        patches=[
            FieldPatch(field="pickup_mode", op="SET", source_quote="can collect", target=Target(kind="PRODUCE_DRAFT", id=tid), proposed_value="can collect"),
            FieldPatch(field="locality", op="SET", source_quote="my location", target=Target(kind="PRODUCE_DRAFT", id=tid), proposed_value="my location"),
        ],
        requested_tool="seller_draft_patch",
        ambiguity=None,
    )
    assert verified_fields(interp_split, fields_split, True, [], profile, today) == {
        "pickup_mode": "BUYER_PICKUP",
        "locality_id": lid,
    }


def test_hindi_telugu_postpositional_dates_rates_and_dispatch_fixes() -> None:
    from datetime import date
    from uuid import uuid4
    from intelligence.contracts import FieldPatch, ModelInterpretation, Selection, Target, Task, TurnRequest
    from intelligence.dialogue import parse_dates
    from intelligence.tools import check_dispatch, checked_terms, draft_rate_reply, fields_for
    from shared.core import Principal

    today = date(2026, 12, 13)
    _, _, hi_r, hi_u, _ = parse_dates("20 दिसंबर से तैयार और 25 दिसंबर तक उपलब्ध", today)
    assert hi_r == date(2026, 12, 20) and hi_u == date(2026, 12, 25)

    _, _, te_r, te_u, _ = parse_dates("డిసెంబర్ 20 నుండి సిద్ధం మరియు డిసెంబర్ 25 వరకు అందుబాటులో", today)
    assert te_r == date(2026, 12, 20) and te_u == date(2026, 12, 25)

    task = Task(kind="PRODUCE_DRAFT", id=uuid4(), revision=1)
    assert draft_rate_reply("25 रुपये", task) == "25 रुपये per kg"
    assert draft_rate_reply("25 రూపాయలు", task) == "25 రూపాయలు per kg"

    prof = {"locality_id": uuid4(), "preferences": {}}
    assert fields_for("कुछ हिस्सा ठीक है", True, prof, today).get("divisible") is True

    tid = uuid4()
    offer_model = ModelInterpretation(
        intent="PREPARE_REVIEW",
        target=Target(kind="LISTING", id=tid),
        patches=[
            FieldPatch(field="commodity", op="SET", source_quote="tomatoes", target=Target(kind="LISTING", id=tid), proposed_value="tomatoes"),
            FieldPatch(field="qty_kg", op="SET", source_quote="100 kg", target=Target(kind="LISTING", id=tid), proposed_value=100),
            FieldPatch(field="rate_paise_per_kg", op="SET", source_quote="25 rupees per kg", target=Target(kind="LISTING", id=tid), proposed_value=2500),
            FieldPatch(field="pickup", op="SET", source_quote="December 20", target=Target(kind="LISTING", id=tid), proposed_value="2026-12-20"),
        ],
        requested_tool="prepare_offer",
        ambiguity=None,
    )
    terms = checked_terms("Offer 100 kg tomatoes at 25 rupees per kg pickup December 20", today, offer_model)
    assert terms == {"qty_kg": 100, "rate_paise_per_kg": 2500, "pickup": date(2026, 12, 20)}

    buyer = Principal(user_id=uuid4(), role="BUYER", session_id=uuid4())
    oid = uuid4()
    read_offer_req = TurnRequest(client_turn_id=uuid4(), modality="TEXT", text="What is the price?", ui_context=Selection(kind="OFFER", id=oid))
    read_offer_model = ModelInterpretation(intent="INFORMATION", target=Target(kind="OFFER", id=oid), patches=[], requested_tool="offer_read", ambiguity=None)
    check_dispatch("what is the price?", buyer, None, read_offer_req, read_offer_model)

    cmp_req = TurnRequest(client_turn_id=uuid4(), modality="TEXT", text="Compare 200 kg at market price")
    cmp_model = ModelInterpretation(intent="INFORMATION", target=Target(kind="NONE"), patches=[], requested_tool="compare_expenses", ambiguity=None)
    check_dispatch("compare 200 kg at market price", buyer, None, cmp_req, cmp_model)


def test_agent_tool_declarations_and_speech_normalization() -> None:
    from adapters.google_agent import _clean_speech_text
    from intelligence.agent_tools import AGENT_SYSTEM_RULES, tool_declarations

    seller_tools = {d["name"] for d in tool_declarations("SELLER")}
    buyer_tools = {d["name"] for d in tool_declarations("BUYER")}
    assert {"lookup_market_price", "save_produce_draft", "prepare_publish_listing", "remember_preference"} <= seller_tools
    assert {"lookup_market_price", "search_marketplace_listings", "save_buyer_goal", "prepare_buyer_offer"} <= buyer_tools
    forbidden = {"approve", "decide", "commit_agreement", "execute_proposal"}
    assert not (forbidden & seller_tools) and not (forbidden & buyer_tools)
    assert "Potato" in AGENT_SYSTEM_RULES
    assert _clean_speech_text("**Tomato** draft saved:\n- 500 kg at ₹25/kg") == "Tomato draft saved:\n500 kg at ₹25/kg"
