"""Regression probes for Wishu commercial inputs. No provider or write access."""
from datetime import date

import pytest

from intelligence.contracts import Clarify
from intelligence.numbers import mentions
from intelligence.tools import checked_terms


@pytest.mark.parametrize("text,rate", [
    ("counter at ₹2500 per 100 kg", 2500),
    ("counter at ₹2500 per qtls", 2500),
    ("counter at ₹2500 per quintal", 2500),
    ("counter at ₹25.50/kg", 2550),
    ("counter at 24 rupees per kg", 2400),
])
def test_counter_preserves_quantity_and_price_span(text, rate):
    assert checked_terms(text, date.today(), None) == {"rate_paise_per_kg": rate}
    value, = mentions(text)
    assert text[value.start:value.end] in {"2500", "25.50", "24"}


@pytest.mark.parametrize("text", [
    "counter at ₹2500 per q", "counter at ₹2500 per 50 kg",
    "counter at ₹2500 per kg per quintal", "counter at ₹2500 per 100 quintals",
    "counter at ₹25.555/kg", "counter at ₹2500.50 per quintal",
    "change budget to ₹10 k", "change budget to ₹10m", "change budget to ₹10kextra",
])
def test_unsupported_amount_never_falls_back_to_kg(text):
    with pytest.raises(Clarify):
        mentions(text)


def test_budget_suffix_and_separate_quantity():
    text = "Change budget to ₹10k"
    budget, = mentions(text)
    assert (budget.field, budget.value, text[budget.start:budget.end]) == ("budget_paise", 1_000_000, "10k")
    assert checked_terms("counter 37 kg at ₹2500 per 100 kg", date.today(), None) == {
        "qty_kg": 37, "rate_paise_per_kg": 2500,
    }


@pytest.mark.parametrize("locale", ["en","hi","te"])
def test_speech_uses_only_canonical_terms_and_dated_market_reference(locale):
    from intelligence.contracts import Answer, InfoCard
    from intelligence.dialogue import spoken_summary
    row = dict(modal_paise_per_kg=2435, market="Mandi", observed_on="2026-11-29")
    card = InfoCard(kind="MARKET", data=dict(prices=[row], commodity="Tomato", kind="HISTORICAL"))
    answer = Answer(outcome="INFORMATION", text="HISTORICAL", cards=[card])
    spoken = spoken_summary(locale,answer)
    assert all(part in spoken for part in ("24","35","2026-11-29","Mandi"))
    assert "HISTORICAL" not in spoken
    offer = InfoCard(kind="OFFER", data=dict(state="OPEN", terms=dict(qty_kg=55,rate_paise_per_kg=2400)))
    spoken = spoken_summary(locale,Answer(outcome="INFORMATION", text="OPEN", cards=[offer]))
    assert "55" in spoken and "24" in spoken and "OPEN" not in spoken


def test_contextual_price_keeps_original_offsets_and_excludes_other_targets():
    from uuid import uuid4
    from intelligence.contracts import Task
    from intelligence.tools import draft_rate_reply
    text = "  Actually, make that 25 rupees."
    task = Task(kind="PRODUCE_DRAFT", id=uuid4(), revision=1)
    number, = mentions(draft_rate_reply(text, task))
    assert text[number.start:number.end] == "25" and number.value == 2500
    assert draft_rate_reply(text, None) == text
    assert draft_rate_reply(text, Task(kind="GOAL", id=uuid4(), revision=1)) == text
    for invalid in ["make that 25 rupees a bag", "make that ₹25k", "make that 25 rupees or 30"]:
        assert draft_rate_reply(invalid, task) == invalid
