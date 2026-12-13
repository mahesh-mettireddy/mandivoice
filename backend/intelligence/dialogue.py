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
    "commodity_missing":("Which crop would you like to check or trade?","आप किस फसल के बारे में पूछना या सौदा करना चाहते हैं?","మీరు ఏ పంట గురించి తెలుసుకోవాలనుకుంటున్నారు లేదా వ్యాపారం చేయాలనుకుంటున్నారు?"),
    "supplier":("Which supplier should be excluded from this goal? Select a listing or name the seller.","इस लक्ष्य से किस विक्रेता को हटाना है? कोई लिस्टिंग चुनें या विक्रेता का नाम बताएँ।","ఈ లక్ష్యం నుండి ఏ సరఫరాదారుని తీసివేయాలి? ఒక జాబితాను ఎంచుకోండి లేదా రైతు పేరు చెప్పండి."),
    "market_no_rate":("No comparable historical market rate was found to calculate that value. Specify a rate per kg.","इस गणना के लिए कोई तुलनीय मंडी भाव नहीं मिला। कृपया प्रति किलो दाम बताएँ।","విలువ లెక్కించడానికి సరిపోయే మార్కెట్ ధర దొరకలేదు. దయచేసి కిలో ధర చెప్పండి."),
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
    "request":("I couldn't hear that clearly. Could you repeat your request?",
               "साफ़ सुनाई नहीं दिया। फिर से बताएँगे?", "సరిగ్గా వినిపించలేదు. మళ్లీ చెబుతారా?"),
    "unscored":("I couldn't verify those words. Could you repeat your request?",
                "बात पक्की नहीं हो पाई। फिर से बताएँगे?", "మాటలు నిర్ధారించలేకపోయాను. మళ్లీ చెబుతారా?"),
    "repeat_terms":("Could you repeat the request with the crop and the amount, including units?",
                    "फ़सल का नाम और मात्रा इकाई के साथ फिर से बताएँगे?", "పంట పేరు, పరిమాణం యూనిట్‌తో మళ్లీ చెబుతారా?"),
    "repeat_rate":("Could you repeat the price in rupees per kilo?",
                   "प्रति किलो भाव रुपये में फिर से बताएँगे?", "కిలో ధర రూపాయల్లో మళ్లీ చెబుతారా?"),
    "retry_limit":("I'm still having trouble hearing. You can type instead or try again in a quieter place.",
                   "अब भी साफ़ नहीं सुन पा रहा हूँ। आप लिख सकते हैं या शांत जगह से फिर बोल सकते हैं।",
                   "ఇంకా స్పష్టంగా వినిపించలేదు. టైప్ చేయండి లేదా నిశ్శబ్ద ప్రదేశంలో మళ్లీ ప్రయత్నించండి."),
}

ASK_MISSING: dict[str, tuple[str, str, str]] = {
    "catalogue": ("Which crop is this for?", "यह किस फसल के लिए है?", "ఇది ఏ పంట కోసం?"),
    "quantity": ("How many whole kilograms?", "कितने पूरे किलो?", "ఎన్ని పూర్తి కిలోలు?"),
    "price": ("What price would you like per kilogram?", "प्रति किलो आप क्या दाम रखना चाहेंगे?", "కిలోకు మీరు ఎంత ధర పెట్టాలనుకుంటున్నారు?"),
    "dates_seller": (
        "When will it be ready, and how long will it be available?",
        "यह कब तैयार होगी और कब तक उपलब्ध रहेगी?",
        "సిద్ధమయ్యే తేదీ, అందుబాటు చివరి తేదీ ఏమి పెట్టాలి?",
    ),
    "ready_on": ("From what date will this be ready?", "यह उपज किस तारीख से तैयार होगी?", "ఇది ఏ తేదీ నుండి సిద్ధమవుతుంది?"),
    "available_until": ("Through what date is this available?", "यह उपज किस तारीख तक उपलब्ध रहेगी?", "ఇది ఏ తేదీ వరకు అందుబాటులో ఉంటుంది?"),
    "place_seller": (
        "Should I use your registered locality ('my locality'), or enter the location in the form?",
        "क्या आपका पंजीकृत स्थान ('मेरे इलाके') इस्तेमाल करूँ, या आप फॉर्म में चुनेंगे?",
        "మీ నమోదిత ప్రాంతం ('నా ప్రాంతం') ఉపయోగించాలా, లేదా ఫారమ్‌లో ఎంచుకుంటారా?",
    ),
    "day_seller": ("Will the buyer pick up or will you deliver?", "खरीदार खुद ले जाएगा या आप पहुँचाएँगे?", "కొనుగోలుదారు తీసుకుంటారా లేదా మీరు అందిస్తారా?"),
    "split_seller": ("Can buyers buy part of this stock (divisible), or only the whole lot?", "क्या खरीदार इसमें से कुछ हिस्सा ले सकते हैं, या केवल पूरा लॉट?", "కొనుగోలుదారులు కొంత భాగం కొనవచ్చా, లేదా మొత్తం లాట్ మాత్రమేనా?"),
    "ready_publish": ("All details are complete, say ‘publish’ to review before publishing.", "सभी विवरण पूरे हैं। प्रकाशित करने के लिए 'प्रकाशित करें' कहें या समीक्षा खोलें।", "అన్ని వివరాలు పూర్తయ్యాయి. ప్రచురించడానికి 'ప్రచురించు' చెప్పండి లేదా సమీక్ష తెరవండి."),
    "dates_buyer": ("By what date do you need delivery or pickup?", "आपको यह माल किस तारीख तक चाहिए?", "మీకు ఈ సరుకు ఏ తేదీలోగా కావాలి?"),
    "budget": ("What is your maximum budget cap, or do you have unlimited budget?", "आपका अधिकतम बजट क्या है, या असीमित बजट है?", "మీ గరిష్ఠ బడ్జెట్ ఎంత, లేదా పరిమితి లేదా?"),
    "place_buyer": ("Should I search anywhere ('any location') or only your locality?", "क्या कहीं से भी ('any location') या केवल आपके क्षेत्र से खोजूँ?", "ఎక్కడి నుండైనా ('ఎక్కడైనా') వెతకాలా లేదా మీ ప్రాంతం నుండేనా?"),
    "day_buyer": ("Do you prefer buyer pickup, seller delivery, or either?", "आप खुद उठाएंगे, विक्रेता पहुँचाएगा, या कोई भी चलेगा?", "మీరు తీసుకుంటారా, రైతు అందిస్తారా, లేదా ఏదైనానా?"),
    "grade": ("Any grade or an exact grade?", "कोई भी ग्रेड या कोई खास ग्रेड?", "ఏ గ్రేడ్ అయినానా లేదా నిర్దిష్ట గ్రేడ్ కావాలా?"),
    "split_buyer": ("Can orders span multiple sellers or only a single seller?", "क्या कई विक्रेताओं से खरीद सकते हैं या केवल एक से?", "అనేక మంది రైతుల నుండీ కొనవచ్చా లేదా ఒక్కరేనా?"),
    "ready_goal": ("Goal details are complete. Say 'activate goal any supplier' or review it in My Plan.", "लक्ष्य पूरा है। शुरू करने के लिए 'लक्ष्य सक्रिय करें' कहें या मेरी योजना देखें।", "లక్ష్యం పూర్తయింది. ప్రారంభించడానికి 'లక్ష్యాన్ని ప్రారంభించు' చెప్పండి లేదా నా ప్రణాళిక చూడండి."),
}


def ask_field(locale: Locale, key: str) -> str:
    return ASK_MISSING[key][{"en": 0, "hi": 1, "te": 2}[locale]]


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

def spoken_money(locale: Locale, paise: int) -> str:
    index = {"en": 0, "hi": 1, "te": 2}[locale]
    whole, coins = divmod(paise, 100)
    price = (f"{whole} rupees", f"{whole} रुपये", f"{whole} రూపాయలు")[index]
    if coins:
        price += (f" and {coins} paise", f" {coins} पैसे", f" {coins} పైసలు")[index]
    return price


def seller_prompt(locale: Locale, record: dict[str, Any], question: str) -> str:
    """Speak only validated draft figures. The card retains the complete field set."""
    fields = record["fields"]
    qty, rate = fields.get("qty_kg"), fields.get("ask_rate_paise_per_kg")
    crop = record.get("commodity")
    if not qty or not crop:
        return question
    index = {"en": 0, "hi": 1, "te": 2}[locale]
    if str(crop).casefold() == "tomato":
        crop = ("tomatoes", "टमाटर", "టమాటాలు")[index]
    if not rate:
        intro = (f"Sure, I can help you sell {qty} kilos of {crop}.",
                 f"ठीक है, आपके पास {qty} किलो {crop} हैं।",
                 f"సరే, మీ దగ్గర {qty} కిలోల {crop} ఉన్నాయి.")[index]
    else:
        price = spoken_money(locale, rate)
        intro = (f"I’ve noted {qty} kilos of {crop} at {price} per kilo.",
                 f"मैंने {qty} किलो {crop} का भाव {price} प्रति किलो रखा है।",
                 f"{qty} కిలోల {crop}కు కిలో ధర {price}గా నమోదు చేశాను.")[index]
    return f"{intro} {question}"

def spoken_summary(locale: Locale, answer: Answer) -> str:
    """Ordinary playback only. Recorded authorization has a separate exact readback."""
    if len(answer.cards) != 1:
        return answer.text
    card = answer.cards[0]
    data = card.data
    index = {"en": 0, "hi": 1, "te": 2}[locale]
    if card.kind == "REVIEW" and data.get("action") == "PUBLISH_LISTING":
        terms = data["canonical_display"]
        check = ("Please check the details before publishing.",
                 "प्रकाशित करने से पहले विवरण जाँच लें।",
                 "ప్రచురించే ముందు వివరాలు చూసుకోండి.")[index]
        return seller_prompt(locale, {"commodity": terms["commodity"], "fields": terms}, check)
    if card.kind == "MARKET" and data.get("prices"):
        row = data["prices"][0]
        rate = row.get("modal_paise_per_kg")
        if rate is None:
            return tr(locale, "no_market")
        price = spoken_money(locale, rate)
        place, day, crop = row["market"], row["observed_on"], data["commodity"]
        return (f"On {day}, {place} reported {price} per kilo for {crop}. This is a reference, not an offer.",
                f"{day} को {place} में {crop} का भाव {price} प्रति किलो था। यह सिर्फ़ जानकारी है।",
                f"{day} న {place}లో {crop} ధర కిలోకు {price}. ఇది సూచన మాత్రమే.")[index]
    if card.kind == "OFFER" and "terms" in data:
        terms = data["terms"]
        qty = terms["qty_kg"]
        price = spoken_money(locale, terms["rate_paise_per_kg"])
        return (f"The offer is for {qty} kilos at {price} per kilo. Check its current status on screen.",
                f"प्रस्ताव {qty} किलो का है, {price} प्रति किलो। स्थिति स्क्रीन पर देखें।",
                f"ఆఫర్ {qty} కిలోలకు, కిలోకు {price}. స్థితి తెరపై చూడండి.")[index]
    return answer.text
