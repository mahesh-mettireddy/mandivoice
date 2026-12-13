"""Wishu language policy. Ambiguous or unsupported values never become draft patches."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from intelligence.contracts import Answer, Clarify, Locale
from intelligence.numbers import LEXEME, mentions, normalize

MESSAGES={
    "number":("Please specify whole kilograms, the rate per kg, and any total budget separately.",
              "कृपया पूरे किलो, प्रति किलो दाम और कुल बजट अलग-अलग बताएँ।",
              "పూర్తి కిలోలు, కిలో ధర, మొత్తం బడ్జెట్ విడిగా చెప్పండి."),
    "pack":("Bags and crates vary. Enter the exact total in whole kg. Fixed packs need a separate agreement.",
            "बोरी या पेटी का सही कुल वजन पूरे किलो में बताएँ। तय पैक अलग रखें।",
            "బస్తాలు, పెట్టెల మొత్తం బరువు పూర్తి కిలోల్లో చెప్పండి. స్థిర ప్యాకులు విడిగా ఉంచండి."),
    "target":("Select a saved task or a specific record first.","पहले कोई सहेजा हुआ काम या रिकॉर्ड चुनें।","ముందుగా పనిని లేదా రికార్డును ఎంచుకోండి."),
    "ambiguous":("I need one clear correction with its unit. Nothing changed. You can also edit the form.",
                 "इकाई सहित सही मान बताएँ। कुछ नहीं बदला। आप फॉर्म भी भर सकते हैं।",
                 "ప్రమాణంతో సరైన విలువ చెప్పండి. ఏదీ మార్చలేదు. ఫారమ్ కూడా వాడవచ్చు."),
    "commodity":("Which crop? Specify paddy or milled rice separately.","कौन सी फसल? धान या चावल अलग बताएँ।","ఏ పంట? వరి లేదా బియ్యం విడిగా చెప్పండి."),
    "help":("Ask for a crop’s market price or give a crop, quantity and price. You can use the forms at any time.",
            "फसल का मंडी भाव पूछें या फसल, मात्रा और दाम बताएँ। फॉर्म का विकल्प भी है।",
            "మార్కెట్ ధర అడగండి లేదా పంట, పరిమాణం, ధర చెప్పండి. ఫారమ్ కూడా వాడవచ్చు."),
    "unavailable":("This service is unavailable. Please type or use the form.","यह सेवा उपलब्ध नहीं है। टाइप करें या फॉर्म का उपयोग करें।","ఈ సేవ అందుబాటులో లేదు. టైప్ చేయండి లేదా ఫారమ్ వాడండి."),
    "review":("Review only. Check all terms and decide on screen.","केवल समीक्षा। शर्तें जाँचकर स्क्रीन पर निर्णय लें।","సమీక్ష మాత్రమే. నిబంధనలు చూసి తెరపై నిర్ణయించండి."),
    "draft":("Private draft saved.","निजी मसौदा सहेजा गया।","వ్యక్తిగత ముసాయిదా భద్రపరిచాం."),
    "missing":("Please complete", "कृपया भरें", "దయచేసి పూరించండి"),
    "stock":("Your listings","आपकी उपज","మీ జాబితాలు"),
    "supply":("Available listings","उपलब्ध उपज","అందుబాటులో ఉన్న జాబితాలు"),
    "market":("Reported wholesale price, not an offer","दर्ज थोक भाव, खरीदी का प्रस्ताव नहीं","నమోదైన టోకు ధర, ఆఫరు కాదు"),
    "no_market":("No comparable report. Choose your price independently.","तुलनीय रिपोर्ट नहीं है। दाम खुद तय करें।","పోల్చదగిన నివేదిక లేదు. ధర మీరు నిర్ణయించండి."),
    "goal":("Private goal saved.","निजी लक्ष्य सहेजा गया।","వ్యక్తిగత లక్ష్యం భద్రపరిచాం."),
    "plan":("Plan at current asks. Nothing reserved.","मौजूदा दाम पर योजना। कुछ आरक्षित नहीं है।","ప్రస్తుత ధరలతో ప్రణాళిక. నిల్వ కేటాయించలేదు."),
    "short":("Still needed","अभी और चाहिए","ఇంకా కావాలి"),
    "price":("Rate","भाव","ధర"),
    "total":("Total","कुल","మొత్తం"),
    "gross":("Gross before costs","खर्च से पहले कुल","ఖర్చులకు ముందు మొత్తం"),
    "quantity":("Quantity","मात्रा","పరిమాణం"),
    "budget":("Budget","बजट","బడ్జెట్"),
    "day":("Collection","उठाव","సేకరణ"),
    "profile":("Profile","प्रोफ़ाइल","ప్రొఫైల్"),
    "kg":("kg","किलो","కిలోలు"),
    "catalogue":("Crop","फसल","పంట"),
    "place":("Location","स्थान","స్థలం"),
    "dates":("Dates","तारीखें","తేదీలు"),
    "split":("Splitting","बँटवारा","విభజన"),
    "grade":("Grade","श्रेणी","గ్రేడ్"),
    "saved":("Saved tasks","सहेजे गए काम","భద్రపరచిన పనులు"),
    "cancel":("Cancelled","रद्द","రద్దు"),
    "earnings":("Agreed value before expenses, not verified payments","समझौते का कुल मूल्य, भुगतान प्रमाण नहीं","ఒప్పందాల విలువ, చెల్లింపు ధ్రువీకరణ కాదు"),
    "history":("Past agreements","पुराने समझौते","గత ఒప్పందాలు"),
    "offers":("Offers","प्रस्ताव","ఆఫర్లు"),
    "activity":("Activity","गतिविधि","కార్యాచరణ"),
    "request":("Review your transcript, then send.","बात जाँचकर भेजें।","వచనం తనిఖీ చేసి పంపండి."),
}


def tr(locale: Locale,key: str) -> str:
    return MESSAGES[key][{"en":0,"hi":1,"te":2}[locale]]


def clarification(locale: Locale,key: str) -> Answer:
    return Answer(outcome="CLARIFICATION",text=tr(locale,key),error_code=key.upper())


def rupees(value: int) -> str:
    amount,coins=divmod(value,100)
    prefix,tail=str(amount)[:-3],str(amount)[-3:]
    groups: list[str]=[]
    while prefix:
        groups.insert(0,prefix[-2:])
        prefix=prefix[:-2]
    return "₹"+",".join([*groups,tail])+(f".{coins:02d}" if coins else "")


def terms_text(locale: Locale,r:dict[str,Any]) -> str:
    fields=r.get("terms") or r.get("fields") or r
    q=fields.get("qty_kg")
    price=fields.get("rate_paise_per_kg") or fields.get("ask_rate_paise_per_kg")
    bits=[str(r["commodity"])] if r.get("commodity") else []
    if q: bits.append(f'{q} {tr(locale,"kg")}')
    if price: bits.append(f'{rupees(price)}/{tr(locale,"kg")}')
    if fields.get("total_paise") is not None: bits.append(f'{tr(locale,"total")} {rupees(fields["total_paise"])}')
    elif q and price: bits.append(f'{tr(locale,"gross")} {rupees(q*price)}')
    if fields.get("budget_paise") is not None: bits.append(f'{tr(locale,"budget")} {rupees(fields["budget_paise"])}')
    if fields.get("pickup"): bits.append(f'{tr(locale,"day")} {fields["pickup"]}')
    return " · ".join(bits)


def words(s: str,phrase: str) -> bool:
    return re.search(r"(?<![\w\u0900-\u097f\u0c00-\u0c7f])(?:"+phrase+r")(?![\w\u0900-\u097f\u0c00-\u0c7f])",s,re.I) is not None


def crops(s:str,aliases:list[tuple[str,UUID]])->list[UUID]:
    # Longest phrase wins within overlapping aliases ("sweet potato").
    tokens=[t[0].casefold() for t in LEXEME.finditer(normalize(s))]
    keys:dict[tuple[str,...],set[UUID]]={}
    for alias,key in aliases:
        parts=tuple(t[0].casefold() for t in LEXEME.finditer(normalize(alias)))
        if parts:
            keys.setdefault(parts,set()).add(key)
    hits:list[UUID]=[]
    i=0
    while i<len(tokens):
        for n in range(min(8,len(tokens)-i),0,-1):
            matches=keys.get(tuple(tokens[i:i+n]))
            if matches:
                if len(matches)>1:
                    raise Clarify("commodity")
                hit=next(iter(matches))
                if hit not in hits: hits.append(hit)
                i+=n
                break
        else:
            i+=1
    return hits


@dataclass(frozen=True)
class Extracted:
    values: dict[str,Any]
    day: date|None


def extract(s:str,today:date)->Extracted:
    s=normalize(s).casefold()
    day=None
    dates=re.findall(r"(?<!\d)\d{4}-\d\d-\d\d(?!\d)",s)
    if len(dates)>1:
        raise Clarify("dates")
    if dates:
        try:
            day=date.fromisoformat(dates[0])
        except ValueError as e:
            raise Clarify("dates") from e
        s=s.replace(dates[0]," ")
    if words(s,"today|आज|ఈరోజు|నేడు"):
        if day: raise Clarify("dates")
        day=today
    if words(s,"tomorrow|రేపు"):
        if day: raise Clarify("dates")
        day=today+timedelta(days=1)
    if words(s,"कल"):
        raise Clarify("dates")
    values={x.field:x.value for x in mentions(s)}
    return Extracted(values,day)
