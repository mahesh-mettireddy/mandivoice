"""Render the immutable proposal only. Unknown actions or terms require manual review."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from authorization.spoken import PHRASES
from shared.core import Fault

ACTIONS = {
    "PUBLISH_LISTING": ("publish listing", "उपज प्रकाशित करें", "పంటను ప్రకటించండి"),
    "CLOSE_LISTING": ("close listing", "उपज की बिक्री बंद करें", "పంట ప్రకటన ముగించండి"),
    "RENEW_LISTING": ("renew listing", "बिक्री की अवधि बढ़ाएँ", "పంట గడువు పెంచండి"),
    "REPLACE_LISTING": ("replace listing", "उपज का विवरण बदलें", "పంట ప్రకటన మార్చండి"),
    "PUBLISH_DEMAND": ("publish demand", "माँग प्रकाशित करें", "అవసరం ప్రకటించండి"),
    "CLOSE_DEMAND": ("close demand", "माँग बंद करें", "అవసరాన్ని ముగించండి"),
    "SUBMIT_OFFER": ("send offer", "प्रस्ताव भेजें", "ఆఫర్ పంపండి"),
    "COUNTER_OFFER": ("counteroffer", "जवाबी प्रस्ताव भेजें", "మారు ఆఫర్ పంపండి"),
    "APPROVE_OFFER": ("approve offer", "प्रस्ताव मंजूर करें", "ఆఫర్ ఆమోదించండి"),
    "REJECT_OFFER": ("reject offer", "प्रस्ताव अस्वीकार करें", "ఆఫర్ తిరస్కరించండి"),
    "WITHDRAW_OFFER": ("withdraw offer", "प्रस्ताव वापस लें", "ఆఫర్ వెనక్కి తీసుకోండి"),
    "PARTIAL_CONSENT": ("independent purchase consent", "अलग खरीद की सहमति", "స్వతంత్ర కొనుగోలు సమ్మతి"),
}
LABELS = {
    "qty_kg": ("quantity","मात्रा","పరిమాణం"),
    "initial_qty_kg": ("initial quantity","शुरुआती मात्रा","మొదటి పరిమాణం"),
    "remaining_qty_kg": ("remaining","शेष","మిగిలింది"),
    "remaining_if_others_fail_kg": ("shortfall if other lots fail","अन्य सौदे न होने पर कमी","ఇతర లాట్లు అందకపోతే లోటు"),
    "rate_paise_per_kg": ("price","दाम","ధర"),
    "total_paise": ("total","कुल","మొత్తం"),
    "gross_paise": ("potential gross","संभावित सकल आय","అంచనా స్థూల ఆదాయం"),
    "commodity": ("crop","फसल","పంట"),
    "variety": ("variety","किस्म","రకం"),
    "declared_grade": ("declared grade","घोषित ग्रेड","ప్రకటించిన గ్రేడ్"),
    "buyer": ("buyer","खरीदार","కొనుగోలుదారు"),
    "seller": ("seller","विक्रेता","విక్రేత"),
    "locality": ("place","स्थान","ప్రాంతం"),
    "localities": ("places","क्षेत्र","ప్రాంతాలు"),
    "locality_scope": ("area","खरीद क्षेत्र","ప్రాంతం"),
    "district": ("district","ज़िला","జిల్లా"),
    "state": ("state","राज्य","రాష్ట్రం"),
    "pin": ("PIN","पिन","పిన్"),
    "pickup": ("collection date","माल लेने का दिन","సేకరణ తేదీ"),
    "pickup_mode": ("collection","माल प्राप्ति","సేకరణ"),
    "available_until": ("available until","उपलब्धता का अंत","అందుబాటు గడువు"),
    "ready_on": ("ready on","तैयार होने की तारीख","సిద్ధమయ్యే తేదీ"),
    "needed_by": ("needed by","ज़रूरत की तारीख","కావలసిన తేదీ"),
    "expires_at": ("expires","समाप्ति","గడువు"),
    "divisible": ("can split","भागों में बिक्री","విడిగా అమ్మవచ్చు"),
    "cancelled_open_offers": ("open offers cancelled","रद्द होने वाले प्रस्ताव","రద్దయ్యే ఆఫర్లు"),
    "current": ("current lot","मौजूदा लॉट","ప్రస్తుత లాట్"),
    "replacement": ("new lot","नया लॉट","కొత్త లాట్"),
    "independent": ("independent purchase","अलग खरीद","స్వతంత్ర కొనుగోలు"),
    "terms_version": ("terms version","शर्तों का संस्करण","నిబంధనల సంచిక"),
}
VALUES = {
    "BUYER_PICKUP": ("buyer collects","खरीदार ले जाएगा","కొనుగోలుదారు తీసుకుంటారు"),
    "SELLER_DELIVERY": ("seller delivers","विक्रेता पहुँचाएगा","విక్రేత అందిస్తారు"),
    "BOTH": ("either","दोनों में से कोई","రెండింటిలో ఏదైనా"),
    "ANY": ("any area","कोई भी क्षेत्र","ఏ ప్రాంతమైనా"),
    "ONLY": ("selected areas only","केवल चुने क्षेत्र","ఎంచుకున్న ప్రాంతాలు మాత్రమే"),
}
ALIASES = {"seller_name":"seller","office_name":"locality","ask_rate_paise_per_kg":"rate_paise_per_kg"}
CONSEQUENCES = {
    "PARTIAL_CONSENT": ("You allow this purchase even if other lots fail. Sending the offer and agreeing require separate approvals.",
        "अन्य सौदे न हों तब भी यह खरीद स्वीकार है। प्रस्ताव भेजने और समझौते की मंजूरी अलग होगी।",
        "ఇతర లాట్లు అందకపోయినా ఈ కొనుగోలుకు సమ్మతి. ఆఫర్ పంపడానికి, ఒప్పందానికి విడిగా ఆమోదం అవసరం."),
    "APPROVE_OFFER": ("Both parties must approve current terms and stock must be available for an agreement.",
        "समझौते के लिए दोनों पक्षों की मौजूदा शर्तों पर मंजूरी और उपलब्ध माल ज़रूरी है।",
        "ఒప్పందానికి ఇరువురి ఆమోదం, సరుకు అందుబాటు అవసరం."),
    "SUBMIT_OFFER": ("The other party receives these terms. Both approvals are still needed.",
        "दूसरे पक्ष को शर्तें भेजी जाएँगी। दोनों की मंजूरी अभी ज़रूरी है।","అవతలి వారికి నిబంధనలు వెళ్తాయి. ఇరువురి ఆమోదం ఇంకా అవసరం."),
    "COUNTER_OFFER": ("New terms replace earlier terms. Previous approvals and consent no longer apply.",
        "नई शर्तें पुरानी शर्तों की जगह लेंगी। पिछली मंजूरी और सहमति अमान्य होंगी।",
        "కొత్త నిబంధనలు అమలవుతాయి. పాత ఆమోదాలు, సమ్మతి చెల్లవు."),
}


def speech_text(row: dict[str, Any], locale: str = "en") -> str:
    index = ("en","hi","te").index(locale)
    action = row["action_kind"]
    if action not in ACTIONS:
        raise Fault("MANUAL_REVIEW_REQUIRED", 422)
    name = ACTIONS[action][index]

    def fields(payload: dict[str, Any]) -> str:
        return ". ".join(render(k,v) for k,v in payload.items() if v is not None and
                         k not in {"id","status","version","confirmed_at"} and not k.endswith(("_id","_hash","_ids")))

    def render(key: str, value: Any) -> str:
        key = ALIASES.get(key,key)
        if key not in LABELS:
            raise Fault("MANUAL_REVIEW_REQUIRED",422)
        label = LABELS[key][index]
        if key in ("pickup_mode","locality_scope"):
            mode = value["mode"] if isinstance(value,dict) else value
            if mode not in VALUES:
                raise Fault("MANUAL_REVIEW_REQUIRED",422)
            value = VALUES[mode][index]
        elif isinstance(value,dict):
            value = fields(value)
        elif isinstance(value,list):
            value = ". ".join(fields(item) for item in value)
        elif isinstance(value,bool):
            value = (("yes","हाँ","అవును") if value else ("no","नहीं","లేదు"))[index]
        elif "paise" in key:
            major,minor = divmod(value,100)
            value = (f"{major} rupees and {minor} paise",f"{major} रुपये और {minor} पैसे",f"{major} రూపాయలు {minor} పైసలు")[index]
            if key.endswith("_kg"):
                value += (" per kilogram"," प्रति किलो"," కిలోకు")[index]
        elif key.endswith("_kg"):
            value = str(value)+(" kilograms"," किलो"," కిలోలు")[index]
        elif key in ("available_until","expires_at"):
            stamp = datetime.fromisoformat(value).astimezone(ZoneInfo("Asia/Kolkata"))
            value = stamp.strftime("%d-%m-%Y %H:%M:%S")+(" India time"," भारतीय समय"," భారత సమయం")[index]
        return f"{label} {value}"

    effect = CONSEQUENCES.get(action,(
        f"Approval will {name} with these terms.",f"मंजूरी पर यह कार्रवाई होगी। {name}।",
        f"ఆమోదిస్తే ఈ చర్య జరుగుతుంది. {name}."))[index]
    yes,no = PHRASES[locale]
    closing = (f"After consenting to recording, say {yes} or {no}.",
               f"रिकॉर्डिंग की सहमति के बाद बोलें {yes} या {no}।",
               f"రికార్డింగ్ సమ్మతి తర్వాత {yes} లేదా {no} అని చెప్పండి.")[index]
    return f"{('Review','जाँच','సమీక్ష')[index]} {name}. {fields(row['canonical_payload'])}. {effect} {closing}"
