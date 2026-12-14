"""Deterministic number, unit and role extraction for English, Hindi and Telugu (R-LANG-03.2, R-AGT-05.2).

The model never decides a number. Every quantity or price an action uses must equal a Mention found here
(or a stored draft value), with the right role.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from intelligence.contracts import Clarify, ModelInterpretation, ModelRequest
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
    "quintal": "quintal quintals qtl qtls quintle क्विंटल क्विन्टल क्विंटलों क्विंटल్ క్వింటాల్ క్వింటాళ్లు క్వింటాలు క్వింటా క్వింటాళ్ల",
    "tonne": "ton tons tonne tonnes टन टनों టన్ను టన్నులు టన్ టన్నుల",
}.items():
    for _w in _words.split():
        UNITS[_w] = _u

RUPEE = {"rupee", "rupees", "rs", "rs.", "inr", "₹", "rupaye", "रुपये", "रुपए", "रुपया", "रुपयों", "रू", "रु", "रु.", "రూపాయలు", "రూపాయి", "రూపాయల", "రూ", "రూ.", "రూపాయిలు", "రూపాయలకు", "రూపాయికి", "రూపాయిలకు", "రూపాయల్లో", "రూపాయలతో"}
PER = {"per", "each", "a", "/", "प्रति", "हर", "के", "ప్రతి", "ప్రతీ", "ఒక్క", "కి", "పర్"} | {"@"}
PRICE_WORDS = {"price", "rate", "at", "cost", "भाव", "दाम", "रेट", "कीमत", "ధర", "రేటు", "ధరకు", "రేట్"}
FILLER_AND = {"and"}


# Offsets refer to canonical NFC code points, never model-provided indices.
LEXEME = re.compile(r"[0-9०-९౦-౯]+(?:[,.][0-9०-९౦-౯]+)*|[^\W\d_]+(?:[\u0900-\u0963\u0c00-\u0c63]+)*|[₹/@+-]")
UNSAFE = {
    "not", "no", "except", "never", "dont", "don't", "isn't", "नहीं", "नही", "मत", "न",
    "వద్దు","కాదు","లేని","కాదని","almost","approximately","about","around","लगभग","సుమారు",
    "or","या","లేదా","minus","negative","घटा","తక్కువ",
}
PACK = {"bag","bags","crate","crates","box","boxes","pack","packs","sack","sacks","बोरी","बोरियां","बोरियाँ","पेटी","बస్తా","బస్తాలు","పెట్టె","పెట్టెలు"}
CAP = {"budget","cap","ceiling","maximum","spend","बजट","सीमा","खर्च","बज़ट","బడ్జెట్","బడ్జెటు","బడ్జెట్టు","ఖర్చు"}
TOTAL = {"total","कुल","మొత్తం"}
KG = {"kg":1,"quintal":100,"tonne":1000}
UNITS.update({"क्विंटल":"quintal","కేజి":"kg","కిలోకి":"kg","కిలోకు":"kg","కిలోలా":"kg"})
WORDS.update({unicodedata.normalize("NFC",k):v for k,v in WORDS.items()})


@dataclass(frozen=True)
class Mention:
    field: str
    value: int
    start: int
    end: int


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC",text)


def bounds(text: str, quote: str) -> tuple[int,int]:
    text,quote = normalize(text),normalize(quote)
    starts={m.start() for m in LEXEME.finditer(text)}
    ends={m.end() for m in LEXEME.finditer(text)}
    hits=[m.span() for m in re.finditer(re.escape(quote),text) if m.start() in starts and m.end() in ends]
    if not hits:
        lex=list(LEXEME.finditer(quote))
        if lex:
            left,right=lex[0].start(),lex[-1].end()
            hits=[(m.start()+left,m.start()+right) for m in re.finditer(re.escape(quote),text)
                  if m.start()+left in starts and m.start()+right in ends]
    if len(hits)!=1:
        raise Clarify("ambiguous")
    return hits[0]


def number(tokens: list[str],i: int) -> tuple[Decimal,int] | None:
    """Recognize a single exact Indian number, including fractional scale prefixes."""
    if i>=len(tokens):
        return None
    j=i
    total=Decimal(0)
    chunk:Decimal|None=None
    previous_scale=10**10
    sadhe=tokens[j] in SADHE
    if sadhe:
        j+=1
    while j<len(tokens):
        t=tokens[j]
        if t in MULTS:
            scale=MULTS[t]
            if scale>=previous_scale and scale!=100:
                raise Clarify("number")
            multiplier=chunk if chunk is not None else Decimal(1)
            if sadhe:
                multiplier+=Decimal("0.5")
                sadhe=False
            if scale==100:
                if multiplier>=100:
                    raise Clarify("number")
                chunk=multiplier*100
            else:
                total+=multiplier*scale
                previous_scale=scale
                chunk=None
        elif t in FRACTIONS or t in WORDS or t[:1].isdigit():
            if t in FRACTIONS:
                value=FRACTIONS[t]
            elif t in WORDS:
                value=Decimal(WORDS[t])
            else:
                if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",t) or len(t)>20:
                    raise Clarify("number")
                value=Decimal(t.replace(",",""))
            if chunk is None:
                chunk=value
            elif t in WORDS and ((chunk%100==0 and chunk>=100 and value<100)
                                or (chunk%100>=20 and chunk%10==0 and value<10)):
                chunk+=value
            else:
                break
        elif t=="and" and chunk is not None and chunk>=100 and j+1<len(tokens) and tokens[j+1] in WORDS:
            pass
        else:
            break
        j+=1
    if j==i:
        return None
    if sadhe and chunk is None:
        raise Clarify("number")
    val=total+(chunk or Decimal(0))+ (Decimal("0.5") if sadhe else 0)
    if tokens[j:j+3]==["and","a","half"]:
        return val+Decimal("0.5"),j+3
    if tokens[j:j+2]==["and","half"]:
        return val+Decimal("0.5"),j+2
    return val,j


def mentions(text: str, *, comparison: bool = False) -> list[Mention]:
    s=normalize(text)
    # Replace validated calendar dates with equal-width whitespace. Other signs
    # and ranges still go through the ambiguity guard with original NFC offsets.
    def calendar(match: re.Match[str]) -> str:
        try:
            date.fromisoformat(match[0].translate(_TRANS))
        except ValueError as problem:
            raise Clarify("dates") from problem
        return " " * len(match[0])

    s = re.sub(r"(?<![\w+\-])\d{4}-\d{2}-\d{2}(?![\w\-])", calendar, s)
    lex=list(LEXEME.finditer(s))
    tokens=[m[0].translate(_TRANS).casefold() for m in lex]
    if PACK.intersection(tokens):
        raise Clarify("pack")
    if UNSAFE.intersection(tokens) or re.search(r"(?i)don['’]t|can['’]t|(?<!\w)[.\-+−]\s*\d|\d\s*[-–—]\s*\d|\d\s*%|\d\s*/\s*\d",s):
        raise Clarify("ambiguous")
    found: list[Mention]=[]
    used_units=set()
    i=0
    while i<len(tokens):
        parsed=number(tokens,i)
        if not parsed:
            i+=1
            continue
        value,end=parsed
        prev=tokens[max(i-3,0):i]
        following=tokens[end:end+3]
        after=tokens[end] if end<len(tokens) else ""
        cap=bool(CAP.intersection(prev) or CAP.intersection(following[:1]))
        money=bool(RUPEE.intersection(prev[-1:]) or after in RUPEE)
        price_before=bool((PRICE_WORDS|{"@","ask"}).intersection(prev[-2:]))
        # Never truncate a currency suffix into a smaller, valid amount.
        if (money or cap or price_before) and after.isalpha() and lex[end-1].end() == lex[end].start():
            if after == "k" and cap and tokens[i].isdigit() and end == i+1:
                value *= 1000
                end += 1
                after = tokens[end] if end < len(tokens) else ""
            elif after not in UNITS and after not in RUPEE:
                raise Clarify("number")
        if (money or cap or price_before) and after in {"k", "m", "mn", "million", "bn", "billion", "q", "lb", "lbs"}:
            raise Clarify("number")
        resume = end
        if after in UNITS and not money:
            field="qty_kg"
            value*=KG[UNITS[after]]
            used_units.add(end)
        else:
            # Check original currency tokens before scaling. Decimal arithmetic
            # alone would silently accept excess precision such as ₹21.000.
            if any(len(token.partition(".")[2]) > 2 for token in tokens[i:end]):
                raise Clarify("number")
            per=end+int(after in RUPEE)
            marker = tokens[per] if per < len(tokens) and tokens[per] in PER else ""
            if marker:
                per += 1
            unit = UNITS.get(tokens[per]) if per < len(tokens) else None
            if marker and per+1 < len(tokens) and tokens[per] == "100" and UNITS.get(tokens[per+1]) == "kg":
                # The denominator belongs to the rate. Keep the source span on the price.
                unit = "quintal"
                per += 1
                resume = per + 1
            if marker and not unit:
                raise Clarify("number")
            if unit and per+1 < len(tokens) and (tokens[per+1] in UNITS or tokens[per+1] in {"per", "/"}):
                raise Clarify("number")
            if unit:
                used_units.add(per)
            for n in range(i-1,max(-1,i-4),-1):
                if n in used_units:
                    break
                if tokens[n] in UNITS:
                    if unit:
                        raise Clarify("number")
                    used_units.add(n)
                    unit=UNITS[tokens[n]]
                    break
            if TOTAL.intersection(prev[-2:]+following[:1]) and not cap:
                raise Clarify("number")
            cost = comparison and bool({"expenses","expense","खर्च","खर्चा","ఖర్చు","ఖర్చులు"}.intersection(prev[-2:]))
            if cost and (unit or price_before or cap):
                raise Clarify("number")
            if cost:
                field="expenses_paise"
                value*=100
            elif cap and not unit and not price_before:
                field="budget_paise"
                value*=100
            elif (money or price_before or unit) and not cap:
                if not unit and not price_before:
                    raise Clarify("number")
                field="rate_paise_per_kg"
                value=value*100/KG[unit or "kg"]
            else:
                raise Clarify("number")
        limit=10**12 if field in {"budget_paise","expenses_paise"} else 10**6
        if value!=value.to_integral_value() or value>limit or value<0 or (not value and field not in {"budget_paise","expenses_paise"}):
            raise Clarify("number")
        if any(m.field==field for m in found):
            raise Clarify("ambiguous")
        found.append(Mention(field,int(value),lex[i].start(),lex[end-1].end()))
        i=resume
    return found


def grounded_mentions(text: str, interpretation: ModelInterpretation) -> list[Mention]:
    """Read-only queries have no patches and must not reject prose words like 'about'."""
    if interpretation.intent == "INFORMATION" or interpretation.requested_tool in {"compare_offer", "compare_expenses"}:
        return []
    return mentions(text)


def validate_interpretation(request:ModelRequest,model:ModelInterpretation,nums:list[Mention]) -> None:
    if model.ambiguity or model.intent in {"CLARIFY","UNSUPPORTED"} or model.requested_tool not in request.allowed_tools:
        raise Clarify("ambiguous")
    if request.target!=model.target:
        raise Clarify("target")
    tool = model.requested_tool
    if model.intent == "INFORMATION" and model.patches:
        raise Clarify("ambiguous")
    required_targets = {
        "prepare_publish":{"PRODUCE_DRAFT"}, "prepare_close":{"LISTING"},
        "prepare_renew":{"LISTING"}, "prepare_replace":{"LISTING"},
        "prepare_counter":{"OFFER"}, "prepare_reject":{"OFFER"}, "prepare_withdraw":{"OFFER"},
        "prepare_agreement_review":{"OFFER"}, "prepare_offer":{"LISTING"},
        "prepare_partial_consent":{"OFFER","LISTING"}, "goal_progress":{"GOAL"},
        "plan":{"GOAL"}, "quote_plan":{"QUOTE_BATCH"},
    }
    if tool in required_targets and model.target.kind not in required_targets[tool]:
        raise Clarify("target")
    if tool in {"seller_draft_patch", "goal_patch", "quote_batch_prepare"}:
        target = {"seller_draft_patch":"PRODUCE_DRAFT","goal_patch":"GOAL","quote_batch_prepare":"QUOTE_BATCH"}[tool]
        if model.intent == "CREATE_DRAFT":
            if model.target.kind != "NONE":
                raise Clarify("target")
        elif model.intent != "PATCH_DRAFT" or (
            model.target.kind != target
            and not (
                tool == "goal_patch"
                and model.target.kind == "LISTING"
                and re.search(r"(?:exclude|omit|remove|skip|छोड़ें|हटाएँ|తీసివేండి)", request.transcript, re.I)
            )
        ):
            raise Clarify("target")
    elif tool == "preview_recovery":
        if model.intent != "PREVIEW" or model.target.kind != "GOAL":
            raise Clarify("target")
    elif tool == "clone_goal":
        if model.intent != "CREATE_DRAFT" or model.target.kind != "GOAL" or model.patches:
            raise Clarify("target")
    elif tool and tool.startswith("prepare_"):
        if model.intent != "PREPARE_REVIEW":
            raise Clarify("target")
    elif model.intent != "INFORMATION":
        raise Clarify("ambiguous")
    seen=set()
    ctx_crop = (
        (request.task_context.commodity if request.task_context else None)
        or (request.recent_topic.commodity if request.recent_topic else None)
    )
    for patch in model.patches:
        if patch.op!="SET" or patch.target!=model.target or patch.field in seen:
            raise Clarify("ambiguous")
        seen.add(patch.field)
        if patch.field == "commodity" and ctx_crop and isinstance(patch.proposed_value, str):
            norm_val = normalize(patch.proposed_value).casefold()
            if norm_val not in normalize(request.transcript).casefold():
                # Allow inherited commodity only if it matches authoritative server context; tools.py re-verifies.
                if normalize(ctx_crop).casefold() not in norm_val and norm_val not in normalize(ctx_crop).casefold():
                    raise Clarify("commodity")
                continue
        start,end=bounds(request.transcript,patch.source_quote)
        if patch.field in {"rate_paise_per_kg","budget_paise","qty_kg"}:
            matches=[n for n in nums if n.start>=start and n.end<=end]
            if len(matches)!=1 or matches[0].field!=patch.field or type(patch.proposed_value) is not int or matches[0].value!=patch.proposed_value:
                raise Clarify("number")
        elif isinstance(patch.proposed_value,str) and normalize(patch.proposed_value) not in normalize(patch.source_quote):
            raise Clarify("ambiguous")
