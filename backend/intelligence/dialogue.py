"""Wishu language policy. Ambiguous or unsupported values never become draft patches."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from intelligence.contracts import Answer, Clarify, Locale
from intelligence.numbers import LEXEME, WORDS, mentions, normalize

NEW_TASK_PATTERN = (
    r"new draft|new goal|new private quotes?|start fresh|start over|restart|"
    r"नया मसौदा|नया लक्ष्य|नया निजी भाव|नई बिक्री|కొత్త ముసాయిదా|కొత్త లక్ష్యం|కొత్త వ్యక్తిగత ధర"
)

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
    "invalid_key":("The configured AI API key was rejected. Check GEMINI_API_KEY in .env or switch AI_PROVIDER=offline.","कॉन्फ़िगर की गई AI API कुंजी अस्वीकार कर दी गई। .env में GEMINI_API_KEY जाँचें या AI_PROVIDER=offline चुनें।","AI API కీ తిరస్కరించబడింది. .envలో GEMINI_API_KEY తనిఖీ చేయండి లేదా AI_PROVIDER=offline ఎంచుకోండి."),
    "quota_exhausted":("Your AI API quota is exhausted. Wait for quota reset or switch AI_PROVIDER=offline (no paid fallback is enabled).","AI API कोटा समाप्त हो गया है। कोटा रीसेट की प्रतीक्षा करें या AI_PROVIDER=offline चुनें।","AI API కోటా అయిపోయింది. కోటా రీసెట్ అయ్యే వరకు వేచి ఉండండి లేదా AI_PROVIDER=offline ఎంచుకోండి."),
    "model_unavailable":("The configured AI model is unavailable. Check GEMINI_TEXT_MODEL / OLLAMA_MODEL in .env.","कॉन्फ़िगर किया गया AI मॉडल उपलब्ध नहीं है। .env में मॉडल का नाम जाँचें।","కాన్ఫిగర్ చేసిన AI మోడల్ అందుబాటులో లేదు. .envలో మోడల్ పేరు తనిఖీ చేయండి."),
    "rate_limit":("AI request limit reached. Please wait a moment and try again.","AI अनुरोध सीमा पूरी हो गई। कृपया थोड़ी देर बाद फिर प्रयास करें।","AI అభ్యర్థన పరిమితి చేరుకుంది. దయచేసి కొద్దిసేపటి తర్వాత ప్రయత్నించండి."),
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
    return re.search(
        r"(?<![\w\u0900-\u0963\u0966-\u097f\u0c00-\u0c7f])(?:"+phrase+r")(?![\w\u0900-\u0963\u0966-\u097f\u0c00-\u0c7f])",
        s,
        re.IGNORECASE,
    ) is not None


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
            if not matches and n==1 and len(tokens[i])>3 and tokens[i].endswith("లు"):
                matches=keys.get((tokens[i][:-2],))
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


_TRANS = str.maketrans("०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯", "01234567890123456789")
_MONTHS = {
    "jan": 1, "january": 1, "जनवरी": 1, "జనవరి": 1,
    "feb": 2, "february": 2, "फरवरी": 2, "फ़रवरी": 2, "ఫిబ్రవరి": 2,
    "mar": 3, "march": 3, "मार्च": 3, "మార్చి": 3,
    "apr": 4, "april": 4, "अप्रैल": 4, "ఏప్రిల్": 4,
    "may": 5, "मई": 5, "మే": 5,
    "jun": 6, "june": 6, "जून": 6, "జూన్": 6,
    "jul": 7, "july": 7, "जुलाई": 7, "జులై": 7, "జూలై": 7,
    "aug": 8, "august": 8, "अगस्त": 8, "ఆగస్టు": 8,
    "sep": 9, "sept": 9, "september": 9, "सितंबर": 9, "सितम्बर": 9, "సెప్టెంబర్": 9,
    "oct": 10, "october": 10, "अक्टूबर": 10, "अक्तूबर": 10, "అక్టోబర్": 10,
    "nov": 11, "november": 11, "नवंबर": 11, "नवम्बर": 11, "నవంబర్": 11,
    "dec": 12, "december": 12, "दिसंबर": 12, "दिसम्बर": 12, "డిసెంబర్": 12,
}
_MONTH_ALT = "|".join(sorted((re.escape(k) for k in _MONTHS), key=len, reverse=True))
_READY_PRE = r"(?:ready(?:\s+(?:on|from))?|from|available\s+from|तैयार|సిద్ధం)"
_UNTIL_PRE = (
    r"(?:available\s+(?:through|until|till)|valid\s+(?:through|until|till)|"
    r"through|until|till|उपलब्ध\s+तक|तक\s+उपलब्ध|के\s+लिए\s+उपलब्ध|అందుబాటు\s+వరకు|వరకు\s+అందుబాటు|వరకు)"
)
_READY_POST = r"(?:से(?:\s+तैयार)?|तैयार|నుండి(?:\s*సిద్ధం)?|నుంచి(?:\s*సిద్ధం)?|సిద్ధం)"
_UNTIL_POST = r"(?:तक(?:\s+उपलब्ध)?|पर्यंत|వరకు(?:\s+అందుబాటులో|\s+అందుబాటు)?)"
_PRE_BOUNDARY = r"(?<![\w\u0900-\u0963\u0966-\u097f\u0c00-\u0c7f])"
_POST_SUFFIX = rf"(?:\s+(?P<suffix>{_READY_POST}|{_UNTIL_POST})(?![\w\u0900-\u0963\u0966-\u097f\u0c00-\u0c7f]))?"
_MONTH_DAY_RE = re.compile(
    rf"(?:{_PRE_BOUNDARY}(?P<prefix>{_READY_PRE}|{_UNTIL_PRE})\s+)?"
    rf"(?:(?P<m1>{_MONTH_ALT})\s+(?P<d1>[0-9०-९౦-౯]{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<y1>[0-9०-९౦-౯]{{4}}))?"
    rf"|(?P<d2>[0-9०-९౦-౯]{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m2>{_MONTH_ALT})(?:,?\s+(?P<y2>[0-9०-९౦-౯]{{4}}))?)"
    rf"(?![\w\u0900-\u0963\u0966-\u097f\u0c00-\u0c7f]){_POST_SUFFIX}",
    re.IGNORECASE,
)
_NUM_WORD_ALT = "|".join(
    sorted(
        (re.escape(k) for k in {**WORDS, "a": 1, "an": 1, "पाँच": 5, "पांच": 5} if isinstance(WORDS.get(k, 1), int)),
        key=len,
        reverse=True,
    )
)
_DURATION_RE = re.compile(
    rf"(?:{_PRE_BOUNDARY}(?P<prefix>available(?:\s+for)?|valid(?:\s+for)?|for(?:\s+the)?(?:\s+next)?|next|उपलब्ध|अगले|అందుబాటులో|రాబోయే)\s+)?"
    rf"(?P<num>[0-9०-९౦-౯]{{1,3}}|{_NUM_WORD_ALT})\s*"
    rf"(?P<unit>days?|weeks?|दिनों|दिन|हफ्ते|हफ़्ते|सप्ताह|రోజులు|రోజుల|వారాలు|వారాల)"
    rf"(?:\s*(?:के\s+लिए|तक|వరకు|పాటు))?(?![\w\u0900-\u0963\u0966-\u097f\u0c00-\u0c7f])",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(rf"(?:{_PRE_BOUNDARY}(?P<prefix>{_READY_PRE}|{_UNTIL_PRE})\s+)?(?P<iso>\d{{4}}-\d\d-\d\d)(?!\d){_POST_SUFFIX}", re.IGNORECASE)
_REL_DAY_RE = re.compile(
    rf"(?:{_PRE_BOUNDARY}(?P<prefix>{_READY_PRE}|{_UNTIL_PRE})\s+)?{_PRE_BOUNDARY}(?P<word>today|tomorrow|आज|ఈరోజు|నేడు|రేపు)(?![\w\u0900-\u0963\u0966-\u097f\u0c00-\u0c7f]){_POST_SUFFIX}",
    re.IGNORECASE,
)


def _resolve_month_date(today: date, month_tok: str, day_tok: str, year_tok: str | None) -> date:
    month = _MONTHS[normalize(month_tok).casefold()]
    day_num = int(day_tok.translate(_TRANS))
    if year_tok:
        yr = int(year_tok.translate(_TRANS))
        try:
            return date(yr, month, day_num)
        except ValueError as e:
            raise Clarify("dates") from e
    try:
        cand = date(today.year, month, day_num)
    except ValueError as e:
        raise Clarify("dates") from e
    if (today - cand).days > 30:
        try:
            cand = date(today.year + 1, month, day_num)
        except ValueError as e:
            raise Clarify("dates") from e
    return cand


@dataclass(frozen=True)
class Extracted:
    values: dict[str, Any]
    day: date | None
    ready_on: date | None = None
    available_until: date | None = None
    duration_days: int | None = None


def parse_dates(
    s: str, today: date
) -> tuple[str, date | None, date | None, date | None, int | None]:
    s = normalize(s).casefold()
    ready_on: date | None = None
    available_until: date | None = None
    unlabeled: date | None = None
    duration_days: int | None = None

    def _assign(prefix: str | None, parsed: date, suffix: str | None = None) -> None:
        nonlocal ready_on, available_until, unlabeled
        pre = (prefix or "").strip()
        post = (suffix or "").strip()
        if (pre and re.fullmatch(_UNTIL_PRE, pre, re.IGNORECASE)) or (post and re.fullmatch(_UNTIL_POST, post, re.IGNORECASE)):
            if available_until and available_until != parsed:
                raise Clarify("dates")
            available_until = parsed
        elif (pre and re.fullmatch(_READY_PRE, pre, re.IGNORECASE)) or (post and re.fullmatch(_READY_POST, post, re.IGNORECASE)):
            if ready_on and ready_on != parsed:
                raise Clarify("dates")
            ready_on = parsed
        else:
            if unlabeled and unlabeled != parsed:
                raise Clarify("dates")
            unlabeled = parsed

    def _sub_iso(m: re.Match[str]) -> str:
        try:
            parsed = date.fromisoformat(m.group("iso"))
        except ValueError as e:
            raise Clarify("dates") from e
        _assign(m.group("prefix"), parsed, m.group("suffix"))
        return " " * len(m.group(0))

    s = _ISO_DATE_RE.sub(_sub_iso, s)

    def _sub_month(m: re.Match[str]) -> str:
        mtok = m.group("m1") or m.group("m2")
        dtok = m.group("d1") or m.group("d2")
        ytok = m.group("y1") or m.group("y2")
        parsed = _resolve_month_date(today, mtok, dtok, ytok)
        _assign(m.group("prefix"), parsed, m.group("suffix"))
        return " " * len(m.group(0))

    s = _MONTH_DAY_RE.sub(_sub_month, s)

    if words(s, "कल"):
        raise Clarify("dates")

    def _sub_rel(m: re.Match[str]) -> str:
        w = m.group("word").casefold()
        parsed = today if w in {"today", "आज", "ఈరోజు", "నేడు"} else today + timedelta(days=1)
        _assign(m.group("prefix"), parsed, m.group("suffix"))
        return " " * len(m.group(0))

    s = _REL_DAY_RE.sub(_sub_rel, s)

    def _sub_dur(m: re.Match[str]) -> str:
        nonlocal duration_days
        ntok = m.group("num").translate(_TRANS).casefold()
        if ntok.isdigit():
            n = int(ntok)
        elif ntok in {"a", "an"}:
            n = 1
        elif ntok in WORDS and isinstance(WORDS[ntok], int):
            n = WORDS[ntok]
        else:
            raise Clarify("dates")
        unit = m.group("unit").casefold()
        mult = 7 if unit.startswith(("week", "हफ", "सप", "వార")) else 1
        total = n * mult
        if not 1 <= total <= 365:
            raise Clarify("dates")
        if duration_days is not None and duration_days != total:
            raise Clarify("dates")
        duration_days = total
        return " " * len(m.group(0))

    s = _DURATION_RE.sub(_sub_dur, s)
    day: date | None
    if unlabeled is None and ready_on and not available_until and not duration_days:
        day = ready_on
    elif unlabeled is None and available_until and not ready_on and not duration_days:
        day = available_until
    else:
        day = unlabeled
    return s, day, ready_on, available_until, duration_days


def extract(s: str, today: date) -> Extracted:
    cleaned, day, ready_on, available_until, duration_days = parse_dates(s, today)
    values = {x.field: x.value for x in mentions(cleaned)}
    return Extracted(values, day, ready_on=ready_on, available_until=available_until, duration_days=duration_days)

def spoken_money(locale: Locale, paise: int) -> str:
    index = {"en": 0, "hi": 1, "te": 2}[locale]
    whole, coins = divmod(paise, 100)
    price = (f"{whole} rupees", f"{whole} रुपये", f"{whole} రూపాయలు")[index]
    if coins:
        price += (f" and {coins} paise", f" {coins} पैसे", f" {coins} పైసలు")[index]
    return price


def seller_prompt(
    locale: Locale,
    record: dict[str, Any],
    question: str,
    *,
    updated_fields: set[str] | None = None,
) -> str:
    """Speak only newly validated fields (or full terms for review). Never repeat stale intro."""
    fields = record["fields"]
    qty, rate = fields.get("qty_kg"), fields.get("ask_rate_paise_per_kg")
    crop = record.get("commodity")
    if not qty or not crop:
        return question
    index = {"en": 0, "hi": 1, "te": 2}[locale]
    if str(crop).casefold() == "tomato":
        crop = ("tomatoes", "टमाटर", "టమాటాలు")[index]

    if updated_fields is None:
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

    parts: list[str] = []
    if {"commodity_id", "qty_kg"} & updated_fields:
        if "ask_rate_paise_per_kg" in updated_fields and rate:
            price = spoken_money(locale, rate)
            parts.append((
                f"Got it, {qty} kilos of {crop} at {price} per kilo.",
                f"ठीक है, {qty} किलो {crop} का भाव {price} प्रति किलो सहेजा।",
                f"సరే, {qty} కిలోల {crop} కిలో ధర {price}గా సేవ్ చేశాను.",
            )[index])
        else:
            parts.append((
                f"Sure, I can help you sell {qty} kilos of {crop}.",
                f"ठीक है, आपके पास {qty} किलो {crop} हैं।",
                f"సరే, మీ దగ్గర {qty} కిలోల {crop} ఉన్నాయి.",
            )[index])
    elif "ask_rate_paise_per_kg" in updated_fields and rate:
        price = spoken_money(locale, rate)
        parts.append((
            f"Noted {price} per kilo.",
            f"प्रति किलो भाव {price} सहेजा गया।",
            f"కిలో ధర {price}గా నమోదు చేశాను.",
        )[index])

    if "ready_on" in updated_fields and fields.get("ready_on"):
        d_ready = str(fields["ready_on"])
        parts.append((
            f"Ready from {d_ready}.",
            f"तैयार होने की तिथि {d_ready} सहेजी।",
            f"సిద్ధమయ్యే తేదీ {d_ready} నమోదు చేశాను.",
        )[index])
    if "available_until" in updated_fields and fields.get("available_until"):
        d_until = str(fields["available_until"])[:10]
        parts.append((
            f"Available through {d_until}.",
            f"{d_until} तक उपलब्ध सहेजा गया।",
            f"{d_until} వరకు అందుబాటులో ఉంటుందని సేవ్ చేశాను.",
        )[index])
    if "locality_id" in updated_fields and fields.get("locality_id"):
        parts.append((
            "Using your registered locality.",
            "आपका पंजीकृत स्थान सहेजा गया।",
            "మీ నమోదిత ప్రాంతం సేవ్ చేశాను.",
        )[index])
    if "pickup_mode" in updated_fields and fields.get("pickup_mode"):
        if fields["pickup_mode"] == "BUYER_PICKUP":
            parts.append(("Buyer pickup noted.", "खरीदार द्वारा उठाव सहेजा गया।", "కొనుగోలుదారు తీసుకెళ్తారని సేవ్ చేశాను.")[index])
        elif fields["pickup_mode"] == "SELLER_DELIVERY":
            parts.append(("Seller delivery noted.", "विक्रेता डिलीवरी सहेजी गई।", "మీరు డెలివరీ చేస్తారని సేవ్ చేశాను.")[index])
        else:
            parts.append(("Pickup or delivery noted.", "उठाव या डिलीवरी सहेजी गई।", "తీసుకోవడం లేదా డెలివరీ సేవ్ చేశాను.")[index])
    if "divisible" in updated_fields and fields.get("divisible") is not None:
        if fields["divisible"]:
            parts.append(("Partial purchases enabled.", "आंशिक बिक्री की अनुमति सहेजी गई।", "పాక్షిక కొనుగోలు అనుమతించాం.")[index])
        else:
            parts.append(("Whole lot only noted.", "केवल पूरा लॉट सहेजा गया।", "మొత్తం లాట్ మాత్రమే అని సేవ్ చేశాను.")[index])

    ack = " ".join(parts)
    return f"{ack} {question}".strip() if ack else question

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
