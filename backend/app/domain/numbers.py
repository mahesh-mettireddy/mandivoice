"""Deterministic number, unit and role extraction for English, Hindi and Telugu (R-LANG-03.2, R-AGT-05.2).

The model never decides a number. Every quantity or price an action uses must equal a Mention found here
(or a stored draft value), with the right role.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

_DEV = "०१२३४५६७८९"
_TEL = "౦౧౨౩౪౫౬౭౮౯"
_TRANS = {ord(c): str(i) for i, c in enumerate(_DEV)} | {ord(c): str(i) for i, c in enumerate(_TEL)}

_HI_0_99 = ["शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस", "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस", "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस", "इकतीस", "बत्तीस", "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस", "चालीस", "इकतालीस", "बयालीस", "तैंतालीस", "चौवालीस", "पैंतालीस", "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास", "इक्यावन", "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ", "साठ", "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ", "सड़सठ", "अड़सठ", "उनहत्तर", "सत्तर", "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उनासी", "अस्सी", "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी", "सत्तासी", "अट्ठासी", "नवासी", "नब्बे", "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पंचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे"]
assert len(_HI_0_99) == 100

_EN = {w: i for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"])}
_EN |= {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}

_TE = {
    "ఒకటి": 1, "ఒక": 1, "ఒక్క": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "అయిదు": 5, "ఆరు": 6, "ఏడు": 7,
    "ఎనిమిది": 8, "తొమ్మిది": 9, "పది": 10, "పదకొండు": 11, "పన్నెండు": 12, "పదమూడు": 13, "పద్నాలుగు": 14,
    "పధ్నాలుగు": 14, "పదునాలుగు": 14, "పదిహేను": 15, "పదహారు": 16, "పదిహేడు": 17, "పద్దెనిమిది": 18,
    "పద్ధెనిమిది": 18, "పంతొమ్మిది": 19, "ఇరవై": 20, "ఇరవయ్యొక్క": 21, "ముప్పై": 30, "నలభై": 40, "యాభై": 50,
    "ఏభై": 50, "అరవై": 60, "డెబ్బై": 70, "ఎనభై": 80, "ఎనభయ్యో": 80, "తొంభై": 90,
}

WORDS: dict[str, int] = {}
WORDS.update(_EN)
WORDS.update({w: i for i, w in enumerate(_HI_0_99)})
WORDS.update({"पांच": 5, "छः": 6, "छ": 6, "पन्द्रह": 15})
WORDS.update(_TE)

MULTS: dict[str, int] = {
    "hundred": 100, "thousand": 1000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "crore": 10_000_000,
    "सौ": 100, "सो": 100, "हज़ार": 1000, "हजार": 1000, "हज़ारों": 1000, "लाख": 100_000, "करोड़": 10_000_000,
    "వంద": 100, "వందల": 100, "వందలు": 100, "నూరు": 100, "నూట": 100, "వెయ్యి": 1000, "వేల": 1000, "వేలు": 1000,
    "లక్ష": 100_000, "లక్షల": 100_000, "లక్షలు": 100_000, "కోటి": 10_000_000,
}

FRACTIONS: dict[str, Decimal] = {
    "डेढ़": Decimal("1.5"), "डेढ": Decimal("1.5"), "ढाई": Decimal("2.5"), "अढ़ाई": Decimal("2.5"),
    "आधा": Decimal("0.5"), "आधी": Decimal("0.5"), "पौन": Decimal("0.75"), "सवा": Decimal("1.25"),
    "ఒకటిన్నర": Decimal("1.5"), "రెండున్నర": Decimal("2.5"), "మూడున్నర": Decimal("3.5"), "నాలుగున్నర": Decimal("4.5"),
    "ఐదున్నర": Decimal("5.5"), "అర": Decimal("0.5"), "half": Decimal("0.5"),
}
SADHE = {"साढ़े", "साढे", "साड़े"}

UNITS: dict[str, str] = {}
for _u, _words in {
    "kg": "kg kgs kilo kilos kilogram kilograms kilogramme kilogrammes किलो किलोग्राम केजी किग्रा किलोग्राम्स "
          "కిలో కిలోలు కిలోల కిలోగ్రాము కిలోగ్రాములు కేజీ కేజీలు కేజీల",
    "quintal": "quintal quintals qtl quintle क्विंटल क्विन्टल क्विंटलों क्विंटल్ క్వింటాల్ క్వింటాళ్లు క్వింటాలు క్వింటా క్వింటాళ్ల",
    "tonne": "ton tons tonne tonnes टन टनों టన్ను టన్నులు టన్ టన్నుల",
}.items():
    for _w in _words.split():
        UNITS[_w] = _u

RUPEE = {"rupee", "rupees", "rs", "rs.", "inr", "₹", "rupaye", "रुपये", "रुपए", "रुपया", "रुपयों", "रू", "रु", "रु.", "రూపాయలు", "రూపాయి", "రూపాయల", "రూ", "రూ.", "రూపాయిలు", "రూపాయలకు", "రూపాయికి", "రూపాయిలకు", "రూపాయల్లో", "రూపాయలతో"}
PER = {"per", "each", "a", "/", "प्रति", "हर", "के", "ప్రతి", "ప్రతీ", "ఒక్క", "కి", "పర్"} | {"@"}
PRICE_WORDS = {"price", "rate", "at", "cost", "भाव", "दाम", "रेट", "कीमत", "ధర", "రేటు", "ధరకు", "రేట్"}
FILLER_AND = {"and"}


@dataclass
class Mention:
    value: Decimal
    start: int
    end: int  # exclusive token index
    text: str
    role: str | None = None  # quantity | price | None
    unit: str | None = None  # kg | quintal | tonne (quantity unit, or the per-unit of a price)


_STRIP = ".,;:!?।()[]{}\"'`“”‘’"


def tokenize(text: str) -> list[str]:
    text = (text or "").translate(_TRANS).replace("₹", " ₹ ").replace("@", " @ ")
    out: list[str] = []
    for raw in text.split():
        t = raw.strip(_STRIP)
        if not t:
            continue
        if re.fullmatch(r"\d{1,3}(,\d{2,3})+(\.\d+)?", t):
            t = t.replace(",", "")
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(\D.*)", t)
        if m:
            out.extend([m.group(1), m.group(2).strip(_STRIP)])
        else:
            m2 = re.fullmatch(r"(\D.*?)(\d+(?:\.\d+)?)", t)
            if m2 and m2.group(1) in ("₹", "rs", "rs."):
                out.extend([m2.group(1), m2.group(2)])
            else:
                out.append(t)
    return [t for t in out if t]


def _is_digit(t: str) -> bool:
    return bool(re.fullmatch(r"\d+(\.\d+)?", t))


def _lc(t: str) -> str:
    return t.casefold()


def _parse_run(tk: list[str], i: int) -> tuple[Decimal, int] | None:
    total, cur, j, got, last_word, last_mult = Decimal(0), Decimal(0), i, False, False, False
    while j < len(tk):
        t = tk[j]
        lt = _lc(t)
        if t in SADHE and not got:
            nxt = _parse_run(tk, j + 1)
            if nxt:
                return nxt[0] + Decimal("0.5"), nxt[1]
            break
        if t in FRACTIONS or lt in FRACTIONS:
            if got:
                break
            return FRACTIONS.get(t, FRACTIONS.get(lt, Decimal(0))), j + 1
        if _is_digit(t) or lt in WORDS or t in WORDS:
            is_word = not _is_digit(t)
            v = Decimal(t) if not is_word else Decimal(WORDS.get(t, WORDS.get(lt, 0)))
            if not got or (cur == 0 and total >= 0 and last_mult):
                cur = v
            elif is_word and last_word and ((cur % 100 == 0 and cur >= 100 and v < 100) or (cur < 100 and cur % 10 == 0 and v < 10 and cur >= 20)):
                cur += v
            elif cur == 0 and total > 0:
                cur = v
            else:
                break
            got, last_word = True, is_word
            last_mult = False
            j += 1
            continue
        if lt in MULTS or t in MULTS:
            m = Decimal(MULTS.get(t, MULTS.get(lt, 0)))
            if m == 100:
                if cur >= 100:
                    break
                cur = (cur or Decimal(1)) * 100
            else:
                total += (cur or Decimal(1)) * m
                cur = Decimal(0)
            got, last_mult, last_word = True, True, True
            j += 1
            continue
        break
    if not got:
        return None
    val = total + cur
    # English "and a half" / "and half"; Telugu/Hindi fractions are standalone tokens
    rest = [_lc(x) for x in tk[j:j + 3]]
    if rest[:3] == ["and", "a", "half"]:
        return val + Decimal("0.5"), j + 3
    if rest[:2] == ["and", "half"]:
        return val + Decimal("0.5"), j + 2
    return val, j


def extract(text: str) -> list[Mention]:
    """Find numbers and assign quantity/price roles from adjacent unit and currency cues."""
    tk = tokenize(text)
    mentions: list[Mention] = []
    i = 0
    while i < len(tk):
        r = _parse_run(tk, i)
        if r and r[1] > i:
            val, j = r
            mentions.append(Mention(val, i, j, " ".join(tk[i:j])))
            i = j
        else:
            i += 1
    used_unit_idx: set[int] = set()
    for m in mentions:
        nxt = tk[m.end] if m.end < len(tk) else ""
        prev = tk[m.start - 1] if m.start > 0 else ""
        if _lc(nxt) in UNITS or nxt in UNITS:
            m.role, m.unit = "quantity", UNITS.get(nxt, UNITS.get(_lc(nxt)))
            used_unit_idx.add(m.end)
            continue
        if _lc(nxt) in RUPEE or nxt in RUPEE or _lc(prev) in RUPEE or prev in RUPEE:
            m.role = "price"
            end = m.end + (1 if (_lc(nxt) in RUPEE or nxt in RUPEE) else 0)
            _price_unit(tk, m, end, used_unit_idx)
            continue
        window = tk[m.end:m.end + 3]
        if any(_lc(w) in PER or w in PER for w in window[:2]) and any((_lc(w) in UNITS or w in UNITS) for w in window):
            m.role = "price"
            _price_unit(tk, m, m.end, used_unit_idx)
            continue
        if _lc(prev) in PRICE_WORDS or prev in PRICE_WORDS:
            m.role = "price"
            _price_unit(tk, m, m.end, used_unit_idx)
    return mentions


def _price_unit(tk: list[str], m: Mention, after: int, used: set[int]) -> None:
    for k in range(after, min(after + 4, len(tk))):
        if k in used:
            continue
        w = tk[k]
        if w in UNITS or _lc(w) in UNITS:
            m.unit = UNITS.get(w, UNITS.get(_lc(w)))
            used.add(k)
            return
    for k in range(max(0, m.start - 3), m.start):
        w = tk[k]
        if (w in UNITS or _lc(w) in UNITS) and k not in used:
            m.unit = UNITS.get(w, UNITS.get(_lc(w)))
            used.add(k)
            return


def find(mentions: list[Mention], role: str) -> list[Mention]:
    return [m for m in mentions if m.role == role]


def grounded(value: Decimal | float | str, mentions: list[Mention], role: str,
             stored: list[Decimal] | None = None) -> bool:
    """A number is grounded only if it equals a mention of the same role (or a stored draft value)."""
    v = Decimal(str(value))
    if any(m.role == role and m.value == v for m in mentions):
        return True
    return bool(stored and v in stored)
