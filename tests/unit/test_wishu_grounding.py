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
