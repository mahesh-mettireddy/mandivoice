from decimal import Decimal as D

import pytest

from app.domain.numbers import extract, find, grounded

CASES = [
    # (text, quantity (value, unit) or None, price (value, per) or None)
    ("I have 500 kilograms of tomatoes", (500, "kg"), None),
    ("I have 500 kg of tomatoes at 22 rupees per kg", (500, "kg"), (22, "kg")),
    ("five hundred kilos tomatoes", (500, "kg"), None),
    ("two and a half quintals of onion", (D("2.5"), "quintal"), None),
    ("sell 2 tonnes of potato for 18 rupees per kilo", (2, "tonne"), (18, "kg")),
    ("twenty five kg", (25, "kg"), None),
    ("one thousand two hundred kg", (1200, "kg"), None),
    ("1,200 kg at ₹ 2000 per quintal", (1200, "kg"), (2000, "quintal")),
    ("500 kg at rs 25 per kg", (500, "kg"), (25, "kg")),
    ("मेरे पास 500 किलो टमाटर हैं", (500, "kg"), None),
    ("पाँच सौ किलो टमाटर", (500, "kg"), None),
    ("दो सौ पचास किलो आलू", (250, "kg"), None),
    ("डेढ़ क्विंटल प्याज", (D("1.5"), "quintal"), None),
    ("साढ़े तीन क्विंटल", (D("3.5"), "quintal"), None),
    ("500 किलो टमाटर 22 रुपये किलो", (500, "kg"), (22, "kg")),
    ("पच्चीस रुपये प्रति किलो", None, (25, "kg")),
    ("एक हज़ार किलो", (1000, "kg"), None),
    ("నా దగ్గర 500 కిలోల టమాటా ఉన్నాయి", (500, "kg"), None),
    ("ఐదు వందల కిలోలు టమాటా", (500, "kg"), None),
    ("రెండు వందల యాభై కిలోలు", (250, "kg"), None),
    ("రెండున్నర క్వింటాళ్లు", (D("2.5"), "quintal"), None),
    ("500 కిలోలు 22 రూపాయలు కిలో", (500, "kg"), (22, "kg")),
    ("ఇరవై ఐదు కిలోలు", (25, "kg"), None),
    ("౫౦౦ కిలో", (500, "kg"), None),
    ("५०० किलो", (500, "kg"), None),
]


@pytest.mark.parametrize("text,qty,price", CASES)
def test_roles(text, qty, price):
    ms = extract(text)
    q = find(ms, "quantity")
    p = find(ms, "price")
    if qty:
        assert q, (text, ms)
        assert (q[0].value, q[0].unit) == (D(qty[0]), qty[1]), (text, ms)
    else:
        assert not q, (text, ms)
    if price:
        assert p, (text, ms)
        assert (p[0].value, p[0].unit) == (D(price[0]), price[1]), (text, ms)


def test_swapped_numbers_not_grounded():
    ms = extract("500 kg at 22 rupees per kg")
    assert grounded(500, ms, "quantity") and grounded(22, ms, "price")
    assert not grounded(22, ms, "quantity") and not grounded(500, ms, "price")


def test_price_without_unit_has_no_unit():
    ms = extract("I want 22 rupees")
    p = find(ms, "price")
    assert p and p[0].unit is None


def test_unknown_words_give_no_mention():
    assert extract("hello how are you") == []
