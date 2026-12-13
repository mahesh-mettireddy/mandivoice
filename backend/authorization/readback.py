"""Render the immutable proposal only. Unknown actions or terms require manual review."""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from authorization.spoken import PHRASES
from shared.core import Fault

_TEXT = json.loads(Path(__file__).with_name("review_text.json").read_text(encoding="utf-8"))
ACTIONS = _TEXT["actions"]
LABELS = _TEXT["fields"]
VALUES = _TEXT["values"]
ALIASES = _TEXT["aliases"]
CONSEQUENCES = _TEXT["effects"]
_MONTHS = (
    "January February March April May June July August September October November December".split(),
    "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
    "జనవరి ఫిబ్రవరి మార్చి ఏప్రిల్ మే జూన్ జూలై ఆగస్టు సెప్టెంబర్ అక్టోబర్ నవంబర్ డిసెంబర్".split(),
)


def _calendar(day: date, index: int) -> str:
    return f"{day.day} {_MONTHS[index][day.month - 1]} {day.year}"


def speech_text(row: dict[str, Any], locale: str = "en") -> str:
    if locale not in PHRASES:
        raise Fault("MANUAL_REVIEW_REQUIRED", 422)
    index = ("en","hi","te").index(locale)
    action = row["action_kind"]
    if action not in ACTIONS or action not in CONSEQUENCES:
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
        if key in ("pickup_mode","locality_scope","pickup_origin","locality_origin"):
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
        elif key in ("ready_on","needed_by","pickup"):
            value = _calendar(date.fromisoformat(value), index)
        elif key in ("available_until","expires_at","review_deadline"):
            stamp = value if isinstance(value,datetime) else datetime.fromisoformat(value)
            if not stamp.tzinfo:
                raise Fault("MANUAL_REVIEW_REQUIRED",422)
            stamp = stamp.astimezone(ZoneInfo("Asia/Kolkata"))
            value = _calendar(stamp,index) + stamp.strftime(" %H:%M:%S") + (
                " India time"," भारतीय समय"," భారత సమయం")[index]
        return f"{label} {value}"

    effect = CONSEQUENCES[action][index]
    try:
        terms = fields(row["canonical_payload"])
        if row.get("expires_at"):
            terms += ". " + render("review_deadline",row["expires_at"])
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        raise Fault("MANUAL_REVIEW_REQUIRED",422) from None
    yes,no = PHRASES[locale]
    closing = (f"After consenting to recording, say {yes} or {no}.",
               f"रिकॉर्डिंग की सहमति के बाद बोलें {yes} या {no}।",
               f"రికార్డింగ్ సమ్మతి తర్వాత {yes} లేదా {no} అని చెప్పండి.")[index]
    return f"{('Review','जाँच','సమీక్ష')[index]} {name}. {terms}. {effect} {closing}"
