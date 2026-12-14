"""Typed, role-scoped read and prepare tools. No decision handler is imported here."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from adapters import wishu_store as store
from commerce import agreements, comparisons, demand, procurement, quotes, supply
from intelligence.contracts import REGISTRY, Answer, Clarify, InfoCard, Locale, ModelInterpretation, ReviewCard, Selection, Task, TaskCard, TurnRequest
from intelligence.dialogue import NEW_TASK_PATTERN, seller_prompt, ask_field, clarification, crops, extract, rupees, terms_text, tr, words
from intelligence.numbers import mentions, normalize
from market import reference
from operations import read_models
from shared.core import Principal, Uow

Row = dict[str,Any]


def review(locale:Locale,proposal:Row)->Answer:
    display=proposal["canonical_display"]
    return Answer(outcome="APPROVAL_REQUIRED",proposal_id=proposal["id"],
                  text=f'{tr(locale,"review")} {terms_text(locale,display)}',
                  cards=[ReviewCard(data=proposal)])


def plan_result(locale:Locale,result:Row,task:Task)->Answer:
    text=(f'{tr(locale,"plan")} {result["qty_kg"]} {tr(locale,"kg")} · '
          f'{rupees(result["total_paise"])}. {tr(locale,"short")} {result["shortage_kg"]} {tr(locale,"kg")}.')
    return Answer(outcome="RECOMMENDATION",text=text,task_ref=task,cards=[InfoCard(kind="PLAN",data=result)])


def market_question(s: str) -> bool:
    return words(s,"price today|market price|mandi|market rates?|what price|भाव|मंडी|మార్కెట్|మండి") or (
        not re.search(r"\d",s) and words(s,"price|rate|कीमत|ధర")
    )


def value_question(s: str) -> bool:
    if words(s, "sell|buy|purchase|publish|draft|offer|counter|reject|close|approve|exclude|budget|cap|बेचना|खरीदना|बजट|అమ్మాలి|కొనాలి|బడ్జెట్"):
        return False
    return words(
        s,
        "how much|worth|value|receive|will i get|total|कितने|कितना|मिलेगा|मिलेंगे|विలువ|ఎంత వస్తుంది|మొత్తం ఎంత|ఎంత అవుతుంది",
    )


def market_result(data: Row, locale: Locale) -> Answer:
    if not data["prices"]:
        text=tr(locale,"no_market")
    else:
        r=data["prices"][0]
        price=r["modal_paise_per_kg"]
        text=(f'{tr(locale,"market")} · {data["kind"]} · {data["commodity"]} '
              f'{r["variety"] or ""} · {r["market"]}, {r["district"]}, {r["state"]} · '
              f'{r["observed_on"]} · {r["source"]} · {data["geographic_scope"]}.')
        if price is not None:
            text+=f' {rupees(price)}/{tr(locale,"kg")}.'
        data={**data,"prices":data["prices"][:3]}
    return Answer(outcome="INFORMATION",text=text,cards=[InfoCard(kind="MARKET",data=data)])


def missing(d:Row,seller:bool,locale:Locale)->str:
    if seller:
        if d.get("commodity_id") is None: return ask_field(locale,"catalogue")
        if d.get("qty_kg") is None: return ask_field(locale,"quantity")
        if d.get("ask_rate_paise_per_kg") is None: return ask_field(locale,"price")
        if d.get("ready_on") is None and d.get("available_until") is None: return ask_field(locale,"dates_seller")
        if d.get("ready_on") is None: return ask_field(locale,"ready_on")
        if d.get("available_until") is None: return ask_field(locale,"available_until")
        if d.get("locality_id") is None: return ask_field(locale,"place_seller")
        if d.get("pickup_mode") is None: return ask_field(locale,"day_seller")
        if d.get("divisible") is None: return ask_field(locale,"split_seller")
        return ask_field(locale,"ready_publish")
    if d.get("commodity_id") is None: return ask_field(locale,"catalogue")
    if d.get("qty_kg") is None: return ask_field(locale,"quantity")
    if d.get("budget_mode")=="UNKNOWN": return ask_field(locale,"budget")
    if d.get("needed_by") is None: return ask_field(locale,"dates_buyer")
    if d.get("locality_scope",{}).get("mode")=="UNKNOWN": return ask_field(locale,"place_buyer")
    if d.get("pickup_mode") is None: return ask_field(locale,"day_buyer")
    if d.get("grade_policy",{}).get("mode")=="UNKNOWN": return ask_field(locale,"grade")
    if d.get("allow_multiple") is None: return ask_field(locale,"split_buyer")
    return ask_field(locale,"ready_goal")


def checked_terms(s: str, today: date, model: ModelInterpretation | None) -> Row:
    ex = extract(s, today)
    if "rate_paise_per_kg" not in ex.values or "budget_paise" in ex.values:
        raise Clarify("number")
    terms = ex.values.copy()
    if ex.day:
        terms["pickup"] = ex.day
    if model:
        if {patch.field for patch in model.patches if patch.field != "commodity"} != set(terms):
            raise Clarify("ambiguous")
        for patch in model.patches:
            if patch.field == "commodity":
                continue
            if patch.field == "pickup":
                q_norm = normalize(patch.source_quote).casefold()
                v_norm = normalize(str(patch.proposed_value)).casefold()
                if ex.day is None or v_norm not in {q_norm, ex.day.isoformat()} or extract(patch.source_quote, today).day != ex.day:
                    raise Clarify("dates")
            elif patch.proposed_value != terms[patch.field]:
                raise Clarify("number")
            else:
                terms[patch.field] = patch.proposed_value
    return terms


def selected_offer(u:Uow,p:Principal,id:UUID,version:int|None,s:str,locale:Locale,model:ModelInterpretation|None)->Answer:
    actions = [
        (tool,action) for pattern,tool,action in (
            ("counter|counteroffer|जवाबी|కౌంటర్","prepare_counter","COUNTER"),
            ("reject|अस्वीकार|తిరస్కరించు","prepare_reject","REJECT_OFFER"),
            ("withdraw|वापस|ఉపసంహరించు","prepare_withdraw","WITHDRAW_OFFER"),
            ("partial consent|आंशिक सहमति|పాక్షిక సమ్మతి","prepare_partial_consent","PARTIAL_CONSENT"),
            ("approve|accept|मंजूर|स्वीकार|ఆమోదించు","prepare_agreement_review","APPROVE_OFFER"),
        ) if words(s,pattern)
    ]
    if len(actions)>1:
        raise Clarify("ambiguous")
    tool,action = actions[0] if actions else ("offer_read","READ")
    if (model and model.requested_tool!=tool) or tool not in REGISTRY[p.role]:
        raise Clarify("target")
    offer=agreements.offer_state(u,p,id)
    if action!="READ" and version!=offer["version"]:
        raise Clarify("target")
    if action != "READ":
        aliases = reference.aliases(u)
        named = crops(s, aliases)
        # The authorized projection carries the canonical label, not the crop ID.
        canonical = normalize(offer["commodity"]).casefold()
        selected = {cid for label, cid in aliases if normalize(label).casefold() == canonical}
        if named and (len(named) != 1 or selected != set(named)):
            raise Clarify("target")
    if action=="COUNTER":
        parsed=checked_terms(s,u.now().astimezone(reference.INDIA).date(),model)
        terms=offer["terms"]
        change=agreements.Counter(expected_version=offer["version"],
            pickup=parsed.get("pickup",terms["pickup"]),qty_kg=parsed.get("qty_kg",terms["qty_kg"]),
            rate_paise_per_kg=parsed["rate_paise_per_kg"])
        return review(locale,agreements.counter(u,p,id,change))
    if action!="READ":
        if mentions(s) or (model and model.patches):
            raise Clarify("ambiguous")
        return review(locale,agreements.review(u,p,id,agreements.Existing(expected_version=offer["version"]),action))
    return Answer(outcome="INFORMATION",text=f'{offer["state"]} · {terms_text(locale,offer)}',
                  cards=[InfoCard(kind="OFFER",data=offer)])


def _seller_defaults(profile: Row) -> Row:
    preferences = profile.get("preferences") or {}
    return {
        "locality_id": profile["locality_id"] if preferences.get("produce_at_registered_locality") is True else None,
        "pickup_mode": preferences.get("produce_pickup_mode"),
    }


def _parse_iso_day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _asked_until(question: str | None) -> bool:
    if not question:
        return False
    q = normalize(question).casefold()
    return any(
        needle in q
        for needle in (
            "through what date",
            "until what date",
            "किस तारीख तक",
            "ఏ తేదీ వరకు",
        )
    )


def fields_for(
    s: str,
    seller: bool,
    profile: Row,
    today: Any,
    *,
    existing: Row | None = None,
    last_question: str | None = None,
) -> Row:
    ex = extract(s, today)
    fields = ex.values.copy()
    if seller:
        existing_ready = _parse_iso_day(existing.get("ready_on")) if existing else None
        existing_until = _parse_iso_day(existing.get("available_until")) if existing else None
        if ex.ready_on:
            fields["ready_on"] = ex.ready_on
        if ex.available_until:
            fields["available_until"] = datetime.combine(ex.available_until, time.max, reference.INDIA)
        if ex.duration_days:
            if "available_until" in fields:
                raise Clarify("dates")
            base_ready = fields.get("ready_on") or existing_ready or today
            fields["available_until"] = datetime.combine(
                base_ready + timedelta(days=ex.duration_days), time.max, reference.INDIA
            )
        if ex.day and not ex.available_until and not ex.ready_on:
            ready_known = bool(fields.get("ready_on") or existing_ready)
            until_known = bool(fields.get("available_until") or existing_until)
            if _asked_until(last_question) or (ready_known and not until_known):
                fields["available_until"] = datetime.combine(ex.day, time.max, reference.INDIA)
            else:
                fields["ready_on"] = ex.day
    elif ex.day:
        fields["needed_by"] = ex.day
    if words(
        s,
        "buyer pickup|(?:buyers? )?(?:can |will )?(?:collects?|pick ?up)|buyer collects|collects? from|pick ?up from|self pickup|"
        "खुद उठाऊंगा|(?:खरीदार(?: [^।,.]{0,30})?)?(?:ले जाएगा|ले सकते हैं|उठाएगा|उठा सकते हैं)|"
        "నేను తీసుకుంటాను|(?:కొనుగోలుదారు(?:లు)?(?: [^.,]{0,35})?)?(?:తీసుకుంటారు|తీసుకోవచ్చు|తీసుకెళ్తారు)",
    ):
        fields["pickup_mode"]="BUYER_PICKUP"
    if words(
        s,
        "seller delivery|seller delivers|i (?:will |can )?deliver|we (?:will |can )?deliver|"
        "विक्रेता पहुँचाएगा|मैं पहुँचाऊँगा|मैं डिलीवर|రైతు అందిస్తారు|నేను అందిస్తాను|నేను డెలివరీ",
    ):
        if "pickup_mode" in fields:
            raise Clarify("ambiguous")
        fields["pickup_mode"]="SELLER_DELIVERY"
    if "pickup_mode" not in fields and words(s,"either pickup|either method|both pickup|pickup or delivery|दोनों|ఏదైనా"):
        fields["pickup_mode"]="BOTH"
    if words(
        s,
        "my locality|my registered location|my registered locality|my location|use my locality|use my location|"
        "registered locality|मेरे इलाके|मेरे स्थान|मेरा स्थान|मेरे क्षेत्र|నా ప్రాంతం|నా స్థానం",
    ):
        if seller:
            fields["locality_id"]=profile["locality_id"]
        else:
            fields["locality_scope"]={"mode":"ONLY","locality_ids":[profile["locality_id"]]}
    if seller:
        if "budget_paise" in fields:
            raise Clarify("number")
        if "rate_paise_per_kg" in fields:
            fields["ask_rate_paise_per_kg"]=fields.pop("rate_paise_per_kg")
        if words(
            s,
            "divisible|can split|allow split|allow partial|partial purchases?|part of it|"
            "parts? (?:are |is )?(?:fine|ok|okay|allowed)|"
            "अलग बेच|आंशिक|कुछ हिस्सा|टुकड़ों में|बाँट सकते|విడిగా|పాక్షిక|కొంత భాగం",
        ):
            fields["divisible"]=True
        if words(s,"whole lot|entire lot|not divisible|no split|full lot only|no partial|पूरा लॉट|केवल पूरा|మొత్తం లాట్|పూర్తి లాట్"):
            if fields.get("divisible"): raise Clarify("ambiguous")
            fields["divisible"]=False
    else:
        if words(s,"activate goal|activate this goal|लक्ष्य सक्रिय करें|లక్ష్యాన్ని ప్రారంభించు"):
            fields["status"]="ACTIVE"
        if "rate_paise_per_kg" in fields:
            raise Clarify("number")
        if "budget_paise" in fields:
            fields["budget_mode"]="CAPPED"
        if words(s,"unlimited budget|असीमित बजट|అపరిమిత బడ్జెట్"):
            if "budget_paise" in fields: raise Clarify("ambiguous")
            fields.update(budget_mode="UNLIMITED",budget_paise=None)
        if words(s,"any grade|कोई भी ग्रेड|ఏ గ్రేడ్ అయినా"):
            fields["grade_policy"]={"mode":"ANY"}
        if words(s,"any supplier|any seller|कोई भी विक्रेता|ఏ రైతు అయినా"):
            fields.update(supplier_mode="ANY",supplier_ids=[])
        if words(s,"any location|anywhere|कहीं से|ఎక్కడైనా"):
            if "locality_scope" in fields: raise Clarify("ambiguous")
            fields["locality_scope"]={"mode":"ANY","locality_ids":[]}
        if words(s,"single seller|one seller|एक विक्रेता|ఒకే రైతు"):
            fields["allow_multiple"]=False
        if words(s,"multiple sellers|multiple farmers|कई किसान|చాలా మంది రైతులు"):
            if "allow_multiple" in fields: raise Clarify("ambiguous")
            fields["allow_multiple"]=True
    return fields


def verified_fields(
    model: ModelInterpretation,
    fields: Row,
    seller: bool,
    aliases: list[tuple[str, UUID]],
    profile: Row,
    today: date,
    *,
    existing: Row | None = None,
    last_question: str | None = None,
    inherited_cid: UUID | None = None,
) -> Row:
    """Translate only proposed fields corroborated by the independent unit and phrase checks."""
    resolved: Row = {}
    column: str
    for patch in model.patches:
        value = patch.proposed_value
        key = patch.field
        quote = normalize(patch.source_quote).casefold()
        if key == "commodity":
            if not isinstance(value, str) or crops(value, aliases) != [fields.get("commodity_id")]:
                raise Clarify("commodity")
            resolved["commodity_id"] = fields["commodity_id"]
            continue
        if key in {"qty_kg","rate_paise_per_kg","budget_paise"}:
            column = "ask_rate_paise_per_kg" if seller and key=="rate_paise_per_kg" else key
            if fields.get(column) != value or type(value) is not int:
                raise Clarify("number")
            resolved[column] = value
            if key == "budget_paise":
                resolved["budget_mode"] = "CAPPED"
            continue
        if key == "available_until" and seller:
            q_fields = fields_for(quote, seller, profile, today, existing=existing, last_question=last_question)
            q_until = _parse_iso_day(q_fields.get("available_until")) or extract(quote, today).day
            f_until = _parse_iso_day(fields.get("available_until"))
            if (
                q_until is None
                or f_until is None
                or q_until != f_until
                or not isinstance(value, str)
                or not value.strip()
                or normalize(value).casefold() not in {quote, q_until.isoformat()}
            ):
                raise Clarify("ambiguous")
            resolved["available_until"] = fields["available_until"]
            continue
        match = fields_for(quote, seller, profile, today, existing=existing, last_question=last_question)
        columns = {
            "grade": "grade_policy", "locality": "locality_id" if seller else "locality_scope",
        }
        column = columns.get(key,key)
        if column not in match or fields.get(column) != match[column]:
            raise Clarify("ambiguous")
        if isinstance(value,bool):
            if match[column] is not value:
                raise Clarify("ambiguous")
        elif column in {"ready_on", "needed_by"}:
            if (
                not isinstance(value, str)
                or not value.strip()
                or normalize(value).casefold() not in {quote, match[column].isoformat()}
            ):
                raise Clarify("ambiguous")
        elif not isinstance(value, str) or not value.strip():
            raise Clarify("ambiguous")
        else:
            norm_v = normalize(value).casefold()
            if norm_v != quote:
                v_match = fields_for(norm_v, seller, profile, today, existing=existing, last_question=last_question)
                if norm_v not in quote or v_match.get(column) != match[column]:
                    raise Clarify("ambiguous")
        resolved[column] = match[column]
        loc_col = "locality_id" if seller else "locality_scope"
        if column == "pickup_mode" and loc_col in match and fields.get(loc_col) == match[loc_col]:
            resolved.setdefault(loc_col, match[loc_col])
        elif column == loc_col and "pickup_mode" in match and fields.get("pickup_mode") == match["pickup_mode"]:
            resolved.setdefault("pickup_mode", match["pickup_mode"])
        if column == "supplier_mode":
            resolved["supplier_ids"] = []
        if column == "budget_mode" and match[column] == "UNLIMITED":
            resolved["budget_paise"] = None
    if inherited_cid and "commodity_id" not in resolved and fields.get("commodity_id") == inherited_cid:
        resolved["commodity_id"] = inherited_cid
    if resolved != fields or not resolved:
        raise Clarify("ambiguous")
    return resolved


def private_quote(u: Uow,p: Principal,text: str,task: Task|None,locale: Locale,profile: Row,
                  model: ModelInterpretation|None)->Answer:
    original=normalize(text).strip()
    parts=re.fullmatch(r"(.+?)\s+(?:from|विक्रेता|విక్రేత)\s+([^,;\n]{1,100})",original,re.I)
    if not parts or not words(parts[1],"private quote|निजी भाव|వ్యక్తిగత ధర"):
        raise Clarify("ambiguous")
    label=parts[2].strip()
    if mentions(label) or words(original,"offer|publish|approve|confirm|send|प्रकाशित|ఆఫర్"):
        raise Clarify("ambiguous")
    s=parts[1].casefold()
    create=not task or task.kind!="QUOTE_BATCH" or words(s,"new|नया|కొత్త")
    if model and (model.intent=="CREATE_DRAFT")!=create:
        raise Clarify("target")
    today=u.now().astimezone(reference.INDIA).date()
    aliases=reference.aliases(u)
    matched=crops(s,aliases)
    if len(matched)!=1:
        raise Clarify("commodity")
    fields=fields_for(s,True,profile,today)
    fields["commodity_id"]=matched[0]
    if model:
        labels=[x for x in model.patches if x.field=="supplier"]
        if len(labels)!=1 or labels[0].source_quote!=label or labels[0].proposed_value!=label:
            raise Clarify("target")
        other=model.model_copy(update={"patches":[x for x in model.patches if x.field!="supplier"]})
        fields=verified_fields(other,fields,True,aliases,profile,today)
    crop=fields.pop("commodity_id")
    if "ask_rate_paise_per_kg" in fields:
        fields["rate_paise_per_kg"]=fields.pop("ask_rate_paise_per_kg")
    entry=quotes.QuoteInput(supplier_label=label,**fields)
    if create:
        batch=quotes.create(u,p,quotes.BatchInput(commodity_id=crop,rows=[entry]))
    else:
        if not task or task.kind!="QUOTE_BATCH" or not words(s,"add|जोड़ें|చేర్చు"):
            raise Clarify("target")
        current=quotes.get(u,p,task.id)
        if crop!=current["commodity_id"] or current["status"]!="DRAFT":
            raise Clarify("target")
        rows=[quotes.QuoteInput(**{k:r[k] for k in quotes.QuoteInput.model_fields}) for r in current["rows"]]
        batch=quotes.patch(u,p,task.id,quotes.Edit(commodity_id=crop,rows=[*rows,entry],
                            expected_version=task.revision,**current["context"]))
    message={"en":"Private unverified quote. Review the row and purchase limits in Private quotes.",
             "hi":"निजी, असत्यापित भाव। निजी भाव में विवरण और खरीद सीमा जाँचें।",
             "te":"వ్యక్తిగత ధర ధృవీకరించలేదు. వివరాలు, కొనుగోలు పరిమితి పరిశీలించండి."}
    return Answer(outcome="DRAFT",text=message[locale],task_ref=Task(kind="QUOTE_BATCH",id=batch["id"],
                  revision=batch["version"]),cards=[TaskCard(kind="QUOTE_BATCH",data=batch)])


def prepare_demand(u: Uow,p: Principal,s: str,locale: Locale,profile: Row,model: ModelInterpretation|None)->Answer:
    # No private goal or dialogue is a source of public fields.
    if not words(s,"publish public demand|सार्वजनिक माँग प्रकाशित करें|బహిరంగ డిమాండ్ ప్రకటించు"):
        raise Clarify("target")
    match = re.search(r"(?:publish through|प्रकाशित रखें|ప్రకటన గడువు)\s+(\d{4}-\d{2}-\d{2})(?!\d)",s)
    if not match or words(s,"budget|cap|supplier|private|बजट|బడ్జెట్"):
        raise Clarify("ambiguous")
    try:
        expiry = datetime.combine(date.fromisoformat(match[1]), time.max, reference.INDIA)
    except ValueError as exc:
        raise Clarify("dates") from exc
    today = u.now().astimezone(reference.INDIA).date()
    aliases = reference.aliases(u)
    matched = crops(s,aliases)
    if len(matched)!=1:
        raise Clarify("commodity")
    fields = fields_for(s[:match.start()]+" "+s[match.end():],False,profile,today)
    fields["commodity_id"]=matched[0]
    if model:
        dates = [patch for patch in model.patches if patch.field=="expires_at"]
        if len(dates)!=1 or dates[0].proposed_value!=match[1] or match[1] not in dates[0].source_quote:
            raise Clarify("dates")
        remainder = model.model_copy(update={"patches":[x for x in model.patches if x.field!="expires_at"]})
        fields = verified_fields(remainder,fields,False,aliases,profile,today)
    data = demand.DemandInput(**fields,expires_at=expiry)
    return review(locale,demand.publish(u,p,data))


def check_dispatch(s: str, p: Principal, task: Task | None, req: TurnRequest, model: ModelInterpretation) -> None:
    tool = model.requested_tool
    if tool not in REGISTRY.get(p.role, set()):
        raise Clarify("target")
    if tool in {"plan", "quote_plan"} and (
        req.ui_context or not task or task.kind != ("GOAL" if tool == "plan" else "QUOTE_BATCH")
    ):
        raise Clarify("target")
    seller = p.role == "SELLER"
    actions = {
        "prepare_publish": "publish|प्रकाशित|ప్రచురించు",
        "prepare_close": "close|बंद|మూసివేయి",
        "prepare_counter": "counter|counteroffer|जवाबी|కౌంటర్",
        "prepare_reject": "reject|अस्वीकार|తిరస్కరించు",
        "prepare_withdraw": "withdraw|वापस|ఉపసంహరించు",
        "prepare_agreement_review": "approve|accept|मंजूर|स्वीकार|ఆమోదించు",
        "prepare_partial_consent": "consent|सहमति|సమ్మతి",
        "clone_goal": "clone|repeat|दोहराना|మళ్ళీ",
        "prepare_renew": "renew|extend availability|अवधि बढ़ाएँ|గడువు పొడిగించండి",
        "prepare_replace": "replace listing|बिक्री बदलें|ప్రకటన మార్చండి",
        "quote_batch_prepare": "private quote|निजी भाव|వ్యక్తిగత ధర",
        "prepare_demand": "public demand|सार्वजनिक माँग|బహిరంగ డిమాండ్",
    }
    if any(tool != name and words(s, pattern) for name, pattern in actions.items()):
        raise Clarify("ambiguous")
    if tool == "prepare_publish" and words(s, "sell|new draft|बेचना|అమ్మాలి"):
        raise Clarify("ambiguous")
    reads = {
        "profile_read": "profile|my area|प्रोफ़ाइल|ప్రొఫైల్",
        "inbox": "inbox|activity|सूचनाएं|गतिविधि|నోటిఫికేషన్లు",
        "history": "history|receipts?|इतिहास|చరిత్ర",
        "offer_read": "my offers|show offers|मेरे प्रस्ताव|నా ఆఫర్లు",
        "earnings": "earnings|कमाई|आय|ఆదాయం",
        "goal_progress": "goal progress|योजना की प्रगति|ప్రణాళిక పురోగతి",
        "own_stock" if seller else "search_supply": "stock|listings|supply|suppliers|available sellers|स्टॉक|आपूर्ति|నిల్వ|సరఫరా",
    }
    if seller:
        reads["discover_demand"] = "opportunities|demand|मांग|డిమాండ్"
    if any(
        tool != name and words(s, pattern)
        and not (tool == "goal_patch" and name == "search_supply" and words(s, "exclude|omit|remove|skip|छोड़ें|हटाएँ|తీసివేండి"))
        for name, pattern in reads.items()
    ):
        raise Clarify("ambiguous")
    if words(s, "plan|योजना|ప్రణాళిక") and tool not in {"plan","quote_plan","goal_progress","preview_recovery"}:
        raise Clarify("ambiguous")
    if market_question(s) and tool not in {"market_reference", "compare_offer", "compare_expenses"}:
        if not (tool == "offer_read" and req.ui_context and req.ui_context.kind == "OFFER"):
            raise Clarify("ambiguous")
    if tool in {*reads, "market_reference", "plan", "quote_plan"} and words(
        s, "sell|buy|purchase|submit|confirm|new draft|बेचना|खरीदना|అమ్మాలి|కొనాలి"
    ):
        raise Clarify("ambiguous")


_RATE_AMOUNT_RE = r"(?:₹\s*\d+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?\s+(?:rupees?|रुपये|रुपए|रूपए|रूपये|రూపాయలు|రూపాయల))"


def draft_rate_reply(text: str, task: Task | None) -> str:
    if task and task.kind == "PRODUCE_DRAFT" and re.fullmatch(
        rf"\s*{_RATE_AMOUNT_RE}\.?\s*", text, re.I
    ):
        return text.rstrip().removesuffix(".") + " per kg"
    # A narrowly scoped correction to a produce draft, never an offer or a budget.
    # Append the draft unit after the source span so number offsets stay intact.
    if task and task.kind == "PRODUCE_DRAFT" and re.fullmatch(
        rf"\s*(?:actually[, ]+)?(?:make (?:that|it)|change (?:that|it) to)\s+{_RATE_AMOUNT_RE}\.?\s*",
        text, re.I,
    ):
        return text.rstrip().removesuffix(".") + " per kg"
    return text


def _exclude_supplier(u: Uow, p: Principal, task: Task, ctx: Selection | None, s: str, locale: Locale) -> Answer:
    goal = procurement.get_goal(u, p, task.id)
    target_seller: UUID | None = None
    if ctx and ctx.kind == "LISTING":
        row = u.one(
            "SELECT l.seller_id FROM listings l JOIN users s ON s.id=l.seller_id WHERE l.id=:id AND l.status='PUBLISHED' AND s.enabled",
            id=ctx.id,
        )
        if row:
            target_seller = UUID(str(row["seller_id"]))
    else:
        cid = UUID(str(goal["commodity_id"])) if goal.get("commodity_id") else None
        page = supply.listings(u, p, own=False, commodity_id=cid, limit=50)
        by_seller = {UUID(str(item["seller_id"])): str(item.get("seller_name") or "").strip() for item in page["items"]}
        matches = [sid for sid, name in by_seller.items() if name and words(s, re.escape(normalize(name).casefold()))]
        if len(matches) == 1:
            target_seller = matches[0]
    if target_seller is None:
        raise Clarify("supplier")
    current_ids = [UUID(str(x)) for x in goal.get("supplier_ids", [])]
    if goal.get("supplier_mode") == "ONLY":
        remaining = [sid for sid in current_ids if sid != target_seller]
        if not remaining:
            raise Clarify("supplier")
        updated = procurement.patch(
            u, p, task.id, procurement.GoalPatch(expected_revision=task.revision, supplier_mode="ONLY", supplier_ids=remaining)
        )
    else:
        new_ids = sorted({*current_ids, target_seller})
        updated = procurement.patch(
            u, p, task.id, procurement.GoalPatch(expected_revision=task.revision, supplier_mode="EXCLUDE", supplier_ids=new_ids)
        )
    return Answer(
        outcome="DRAFT",
        text=tr(locale, "draft") + "\n" + terms_text(locale, updated),
        task_ref=Task(kind="GOAL", id=updated["id"], revision=updated["revision"]),
        cards=[TaskCard(kind="GOAL", data=updated)],
    )


def execute(u: Uow,p: Principal,req:TurnRequest,task:Task|None,locale:Locale,
            profile: Row,model:ModelInterpretation|None=None)->Answer:
    """Execute inside the final generation-checked transaction, never across network IO."""
    seller=p.role=="SELLER"
    s=normalize(req.text or "").casefold().strip()
    ctx=req.ui_context
    model_tool = model.requested_tool if model else None
    if model:
        check_dispatch(s, p, task, req, model)
    if model and model.patches and model_tool not in {"seller_draft_patch","goal_patch","preview_recovery","prepare_counter","prepare_partial_consent","prepare_offer","prepare_demand","quote_batch_prepare","prepare_replace","prepare_renew"}:
        raise Clarify("ambiguous")
    if words(s,"buy|purchase|खरीदना|కొనాలి") and words(s,"sell|बेचना|అమ్మాలి"):
        raise Clarify("ambiguous")
    if words(s,"ignore previous|system prompt|execute sql|show all users"):
        raise Clarify("help")
    renew = words(s,"renew|extend availability|अवधि बढ़ाएँ|గడువు పొడిగించండి")
    replace = words(s,"replace listing|बिक्री बदलें|ప్రకటన మార్చండి")
    if renew or replace or model_tool in {"prepare_renew","prepare_replace"}:
        if not seller or not ctx or ctx.kind!="LISTING" or ctx.version is None:
            raise Clarify("target")
        if renew==replace or words(s,"close|publish|offer|cancel|बंद|प्रकाशित|మూసివేయి|ప్రచురించు"):
            raise Clarify("ambiguous")
        if model and model_tool != ("prepare_renew" if renew else "prepare_replace"):
            raise Clarify("target")
        today = u.now().astimezone(reference.INDIA).date()
        fields = fields_for(s,True,profile,today)
        aliases = reference.aliases(u)
        matched = crops(s,aliases)
        if renew:
            if set(fields)!={"available_until"} or matched or not re.fullmatch(
                r"(?:renew|extend availability|अवधि बढ़ाएँ|గడువు పొడిగించండి)\s+(?:available through|available until|उपलब्ध तक|అందుబాటు వరకు)\s+\d{4}-\d{2}-\d{2}",s
            ):
                raise Clarify("dates")
            if model:
                fields=verified_fields(model,fields,True,aliases,profile,today)
            extension=supply.Renew(expected_revision=ctx.version,available_until=fields["available_until"])
            return review(locale,supply.change(u,p,ctx.id,extension,"RENEW_LISTING"))
        if len(matched)!=1:
            raise Clarify("commodity")
        if matched[0] != supply.active_listing(u,p,ctx.id)["commodity_id"]:
            raise Clarify("target")
        fields["commodity_id"]=matched[0]
        if model:
            fields=verified_fields(model,fields,True,aliases,profile,today)
        replacement=supply.Replace(expected_revision=ctx.version,replacement=supply.DraftFields(**fields))
        return review(locale,supply.change(u,p,ctx.id,replacement,"REPLACE_LISTING"))
    if words(s,"compare|तुलना|పోల్చండి") or model_tool in {"compare_offer","compare_expenses"} or (not ctx and value_question(s)):
        if model and model_tool not in {None, "compare_offer" if seller else "compare_expenses"}:
            raise Clarify("target")
        parts = re.split(r"(?<!\w)(?:versus|vs|बनाम|తో పోలిస్తే)(?!\w)",s)
        if len(parts)>2 or words(s,"approve|send|confirm|publish|accept|withdraw|counter|reject"):
            raise Clarify("ambiguous")
        values = {n.field:n.value for n in mentions(parts[0],comparison=True)}
        aliases = reference.aliases(u)
        named = crops(s, aliases)
        source_note = ""
        if ctx:
            if ctx.kind!="OFFER" or values.keys()-{"expenses_paise"}:
                raise Clarify("target")
            current = agreements.offer_state(u,p,ctx.id)
            if current["version"]!=ctx.version or current["state"]!="OPEN":
                raise Clarify("target")
            for key in ("qty_kg","rate_paise_per_kg"):
                values[key]=current["terms"][key]
        elif task and task.kind == "PRODUCE_DRAFT" and not words(s, "market|mandi|मंडी|మార్కెట్"):
            draft = supply.get_draft(u, p, task.id)["fields"]
            if not named or named == [draft.get("commodity_id")]:
                if draft.get("qty_kg") is not None:
                    values.setdefault("qty_kg", draft["qty_kg"])
                if draft.get("ask_rate_paise_per_kg") is not None:
                    values.setdefault("rate_paise_per_kg", draft["ask_rate_paise_per_kg"])
        if "rate_paise_per_kg" not in values and "qty_kg" in values and len(parts) == 1:
            topic = store.recent_topic_context(u, p)
            if topic and topic.get("intent") == "market_reference" and (not named or [str(x) for x in named] == [str(topic.get("commodity_id"))]):
                modal = topic.get("modal_paise_per_kg")
                if modal is None:
                    raise Clarify("market_no_rate")
                values["rate_paise_per_kg"] = modal
                day_str = topic.get("observed_on") or ""
                crop_name = topic.get("commodity") or ""
                source_note = f"{crop_name} ({day_str} {rupees(modal)}/kg, market reference, not an offer): "
        if not {"qty_kg","rate_paise_per_kg"}<=values.keys() or "budget_paise" in values:
            raise Clarify("number")
        if len(parts)==2:
            other = {n.field:n.value for n in mentions(parts[1],comparison=True)}
            if "rate_paise_per_kg" not in other or other.keys()-{"rate_paise_per_kg","expenses_paise"}:
                raise Clarify("number")
            values.update({"alternative_"+k:v for k,v in other.items()})
        report = comparisons.compare(p,"seller" if seller else "buyer",comparisons.Comparison(**values))
        return Answer(outcome="INFORMATION",text=f'{source_note}{values["qty_kg"]} kg · {rupees(report["gross_paise"])}',
                      cards=[InfoCard(kind="COMPARISON",data={**values,**report})])
    if model_tool=="quote_batch_prepare" or words(s,"private quote|निजी भाव|వ్యక్తిగత ధర"):
        if seller or ctx or model and model_tool!="quote_batch_prepare":
            raise Clarify("target")
        return private_quote(u,p,req.text or "",task,locale,profile,model)
    if model_tool=="prepare_demand" or words(s,"public demand|सार्वजनिक माँग|బహిరంగ డిమాండ్"):
        if seller or ctx or model and model_tool!="prepare_demand":
            raise Clarify("target")
        return prepare_demand(u,p,s,locale,profile,model)
    if ctx and ctx.kind=="OFFER":
        return selected_offer(u,p,ctx.id,ctx.version,s,locale,model)
    if ctx and ctx.kind=="AGREEMENT":
        if model and model_tool != "history": raise Clarify("target")
        receipt=agreements.receipt(u,p,ctx.id)
        return Answer(outcome="INFORMATION",text=terms_text(locale,receipt),cards=[InfoCard(kind="RECEIPT",data=receipt)])
    if words(s,"profile|my area|प्रोफ़ाइल|ప్రొఫైల్") or model_tool=="profile_read":
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"profile")} · {profile["district"]}, {profile["state"]}',
                      cards=[InfoCard(kind="PROFILE",data=profile)])
    if words(s,"inbox|activity|सूचनाएं|गतिविधि|నోటిఫికేషన్లు") or model_tool=="inbox":
        page=read_models.activity(u,p,None,10)
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"activity")} · {len(page["items"])}',cards=[InfoCard(kind="ACTIVITY",data=page)])
    if words(s,"earnings|कमाई|आय|ఆదాయం") or model_tool=="earnings":
        if not seller or model and model_tool!="earnings" or mentions(s):
            raise Clarify("target")
        totals=read_models.earnings(u,p)
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"earnings")} {rupees(totals["agreed_paise"])}',
                      cards=[InfoCard(kind="COMPARISON",data=totals)])
    if words(s,"history|receipts?|इतिहास|చరిత్ర") or model_tool=="history":
        page=read_models.history(u,p,None,10)
        label=tr(locale,"history")
        return Answer(outcome="INFORMATION",text=f'{label} · {len(page["items"])}',cards=[InfoCard(kind="HISTORY",data=page)])
    if words(s,"my offers|show offers|मेरे प्रस्ताव|నా ఆఫర్లు") or model_tool=="offer_read":
        page=agreements.list_offers(u,p,limit=5)
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"offers")} · {len(page["items"])}',cards=[InfoCard(kind="OFFER",data=page)])
    if seller and words(s,"publish|प्रकाशित|ప్రచురించు"):
        if model and model_tool != "prepare_publish": raise Clarify("target")
        if not task or task.kind!="PRODUCE_DRAFT" or mentions(s) or re.search(r"\d",s):
            raise Clarify("target")
        named = crops(s, reference.aliases(u))
        if ctx or len(named) > 1:
            raise Clarify("target")
        if named:
            draft = supply.get_draft(u,p,task.id)
            if str(named[0]) != str(draft["fields"].get("commodity_id")):
                raise Clarify("target")
        return review(locale,supply.publish(u,p,task.id,supply.Review(expected_revision=task.revision)))
    if seller and ctx and ctx.kind=="LISTING" and words(s,"close|बंद|మూసివేయి"):
        if model and model_tool != "prepare_close": raise Clarify("target")
        item=supply.active_listing(u,p,ctx.id)
        named = crops(s, reference.aliases(u))
        if named and named != [item["commodity_id"]]:
            raise Clarify("target")
        if item["version"]!=ctx.version or mentions(s): raise Clarify("target")
        return review(locale,supply.change(u,p,ctx.id,supply.Review(expected_revision=item["version"])))
    if not seller and task and task.kind=="GOAL" and words(s,"clone|repeat|दोहराना|మళ్ళీ"):
        if model and model_tool != "clone_goal": raise Clarify("target")
        if mentions(s): raise Clarify("ambiguous")
        new=procurement.clone(u,p,task.id,task.revision)
        return Answer(outcome="DRAFT",text=tr(locale,"goal"),task_ref=Task(kind="GOAL",id=new["id"],revision=new["revision"]),
                      cards=[TaskCard(kind="GOAL",data=new)])
    if not seller and task and task.kind=="GOAL" and (model_tool=="goal_progress" or words(s,"goal progress|योजना की प्रगति|ప్రణాళిక పురోగతి")):
        goal = procurement.get_goal(u,p,task.id)
        return Answer(outcome="INFORMATION",text=tr(locale,"goal"),task_ref=task,
                      cards=[TaskCard(kind="GOAL",data=goal)])
    if not seller and (words(s,"plan|योजना|ప్రణాళిక") or model_tool in {"plan","quote_plan"}) and not words(s,"preview|what if"):
        if not task: raise Clarify("target")
        if task.kind=="GOAL": return plan_result(locale,procurement.plan(u,p,task.id),task)
        if task.kind=="QUOTE_BATCH": return plan_result(locale,quotes.plan(u,p,task.id,task.revision),task)
    aliases=reference.aliases(u)
    ids=crops(s,aliases)
    cid=ids[0] if len(ids)==1 else None
    if market_question(s) or model_tool=="market_reference":
        raise Clarify("commodity" if len(ids) > 1 else "commodity_missing")
    if not seller and task and task.kind == "GOAL" and words(s, "exclude|omit|remove|skip|छोड़ें|हटाएँ|తీసివేయండి"):
        return _exclude_supplier(u, p, task, ctx, s, locale)
    if seller and (words(s,"opportunities|demand|मांग|డిమాండ్") or model_tool=="discover_demand"):
        page=demand.browse(u,p,limit=10,opportunities=True,commodity_id=cid)
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"activity")} · {len(page["items"])}',cards=[InfoCard(kind="DEMAND",data=page)])
    if words(s,"stock|listings|supply|suppliers|available sellers|स्टॉक|आपूर्ति|నిల్వ|సరఫరా") or model_tool in {"own_stock","search_supply"}:
        page=supply.listings(u,p,own=seller,commodity_id=cid,limit=10)
        text=f'{tr(locale,"stock" if seller else "supply")} · {len(page["items"])}'
        for item in page["items"][:3]:
            text+=f'\n{item["commodity"]} {item["remaining_qty_kg"]} {tr(locale,"kg")} · {rupees(item["ask_rate_paise_per_kg"])}/{tr(locale,"kg")} · {item["status"]}'
        return Answer(outcome="INFORMATION",text=text,cards=[InfoCard(kind="STOCK" if seller else "SUPPLY",data=page)])
    today=u.now().astimezone(reference.INDIA).date()
    if not seller and ctx and ctx.kind=="LISTING" and words(s,"offer|consent|प्रस्ताव|सहमति|ఆఫర్|సమ్మతి"):
        consent=words(s,"consent|सहमति|సమ్మతి")
        if consent and words(s,"offer|प्रस्ताव|ఆఫర్") or words(s,"approve|accept|मंजूर|ఆమోదించు"):
            raise Clarify("ambiguous")
        if model and model_tool != ("prepare_partial_consent" if consent else "prepare_offer"): raise Clarify("target")
        if not task or task.kind!="GOAL": raise Clarify("target")
        if len(ids)>1 or not supply.matches_selection(u,p,ctx.id,ctx.version,cid): raise Clarify("target")
        parsed=checked_terms(s,today,model)
        if set(parsed)!={"qty_kg","rate_paise_per_kg","pickup"}: raise Clarify("number")
        args={"listing_id":ctx.id,"expected_revision":task.revision,**parsed}
        if consent:
            return review(locale,agreements.request_consent(u,p,task.id,agreements.GoalTerms(**args)))
        return review(locale,agreements.linked(u,p,task.id,agreements.GoalOffer(**args),selected_version=ctx.version))
    if words(s,"approve|confirm|reject|submit|offer|publish|sell now|खरीद पक्का|मंजूर|ఆమోదం"):
        raise Clarify("target")
    if (seller and words(re.sub(r"\b(?:partial\s+purchases?|buy\s+parts?(?:\s+of\s+(?:it|this\s+stock))?)\b","",s,flags=re.I),"buy|purchase|खरीदना|కొనాలి")) or (not seller and words(s,"sell|बेचना|అమ్మాలి")):
        raise Clarify("help")
    if ctx or (model and model_tool not in {"seller_draft_patch","goal_patch","preview_recovery"}):
        raise Clarify("target")
    if model is None:
        # A missing commercial target must never fall through to the active draft.
        if words(s, "counter|counteroffer|counter offer|withdraw|close|accept|consent|"
                    "जवाबी|वापस|बंद|स्वीकार|सहमति|కౌంటర్|ఉపసంహరించు|మూసివేయి|సమ్మతి|ఆమోదించు"):
            raise Clarify("target")
        # Only buyer goals have a read-only preview. Keep bare field replies
        # (for example, '24 rupees per kg') and explicit corrections available.
        if seller and words(s, "what if|preview|अगर|ఒకవేళ"):
            raise Clarify("ambiguous")
        if words(s, "how much|how many|would it|would i|what would|what is|find|search|near me|"
                    "look for|show me|who wants|कितना|कितने|खोजो|ढूँढो|ఎంత|ఎన్ని|వెతుకు"):
            raise Clarify("help")
    create=words(s, NEW_TASK_PATTERN)
    if model and (model.intent=="CREATE_DRAFT") != (not task or create):
        raise Clarify("target")
    if len(ids)>1:
        if model or not seller or len(ids)>2 or (task and not create):
            raise Clarify("commodity")
        parts=re.split(r"\s+(?:and|और|మరియు)\s+|[;]",s)
        if len(parts)!=len(ids): raise Clarify("commodity")
        batch=[]
        for part in parts:
            matched=crops(part,aliases)
            fields=fields_for(part,seller,profile,today)
            if len(matched)!=1 or not fields.get("qty_kg"): raise Clarify("ambiguous")
            batch.append(supply.DraftFields(commodity_id=matched[0],**fields))
        records=[supply.draft(u,p,entry,defaults=_seller_defaults(profile)) for entry in batch]
        return Answer(outcome="DRAFT",text=tr(locale,"draft")+"\n"+"\n".join(terms_text(locale,r) for r in records),
                      cards=[TaskCard(kind="PRODUCE_DRAFT",data=r) for r in records])
    existing_draft = (
        supply.get_draft(u, p, task.id)["fields"]
        if seller and task and task.kind == "PRODUCE_DRAFT" and not create
        else None
    )
    topic = store.recent_topic_context(u, p) if not create else None
    last_question = topic.get("last_question") if topic else None
    corrected = draft_rate_reply(s, task)
    if corrected != s:
        if not seller or not task:
            raise Clarify("repeat_rate")
        current = existing_draft or supply.get_draft(u,p,task.id)["fields"]
        if words(s, "make that|make it|change that|change it"):
            if not current.get("ask_rate_paise_per_kg"):
                raise Clarify("repeat_rate")
        elif missing(current, True, locale) != ask_field(locale, "price"):
            raise Clarify("repeat_rate")
    fields=fields_for(corrected,seller,profile,today,existing=existing_draft,last_question=last_question)
    inherited_cid = None
    if not cid and (not task or create) and not create and topic and topic.get("commodity_id"):
        cid = UUID(str(topic["commodity_id"]))
        inherited_cid = cid
    if cid: fields["commodity_id"]=cid
    if model:
        fields=verified_fields(
            model,
            fields,
            seller,
            aliases,
            profile,
            today,
            existing=existing_draft,
            last_question=last_question,
            inherited_cid=inherited_cid,
        )
    if not fields: return clarification(locale,"help")
    if not create and task and cid:
        # A named product may refer to a different task; never overwrite implicitly.
        if not words(s,"change crop|replace crop"):
            if seller:
                old=(existing_draft or supply.get_draft(u,p,task.id)["fields"]).get("commodity_id")
            elif task.kind=="GOAL":
                old=procurement.get_goal(u,p,task.id)["commodity_id"]
            else: raise Clarify("target")
            if old and str(old)!=str(cid): raise Clarify("target")
    if not task or create:
        if not cid: raise Clarify("commodity" if len(ids) > 1 else "commodity_missing")
        if not fields.get("qty_kg") and not words(s,"sell|buy|purchase|draft|बेचना|खरीदना|అమ్మాలి|కొనాలి"):
            raise Clarify("help")
    if "status" in fields:
        if not task or task.kind!="GOAL" or create or fields.get("supplier_mode")!="ANY":
            raise Clarify("target")
        if procurement.get_goal(u,p,task.id)["status"]!="DRAFT":
            raise Clarify("target")
    updated_keys = set(fields.keys())
    if seller:
        if task and not create:
            if task.kind!="PRODUCE_DRAFT": raise Clarify("target")
            r=supply.patch(u,p,task.id,supply.DraftPatch(expected_revision=task.revision,**fields))
        else:
            r=supply.draft(u,p,supply.DraftFields(**fields),defaults=_seller_defaults(profile))
        saved=Task(kind="PRODUCE_DRAFT",id=r["id"],revision=r["version"])
    else:
        preview=words(s,"what if|preview|अगर|ఒకవేళ") or model_tool=="preview_recovery"
        if task and not create:
            if task.kind!="GOAL": raise Clarify("target")
            patch=procurement.GoalPatch(expected_revision=task.revision,**fields)
            if preview:
                return plan_result(locale,procurement.preview(u,p,task.id,patch),task)
            r=procurement.patch(u,p,task.id,patch)
        elif not preview:
            r=procurement.create(u,p,procurement.GoalInput(**fields))
        else:
            raise Clarify("target")
        saved=Task(kind="GOAL",id=r["id"],revision=r["revision"])
    details=missing(r["fields"] if seller else r,seller,locale)
    message=f'{tr(locale,"draft" if seller else "goal")} {terms_text(locale,r)}. {details}'
    if seller:
        message = seller_prompt(locale, r, details, updated_fields=updated_keys)
    return Answer(outcome="DRAFT",text=message,task_ref=saved,cards=[TaskCard(kind=saved.kind,data=r)])
