"""Typed, role-scoped read and prepare tools. No decision handler is imported here."""
from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from commerce import agreements, demand, procurement, quotes, supply
from intelligence.contracts import Answer, Clarify, InfoCard, Locale, ReviewCard, Task, TaskCard, TurnRequest
from intelligence.dialogue import clarification, crops, extract, rupees, terms_text, tr, words
from intelligence.numbers import normalize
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


def market_result(u:Uow,cid:UUID,area:Row,locale:Locale)->Answer:
    data=reference.reference(u,cid,area["locality_id"])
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
    required={"catalogue":["commodity_id"],"quantity":["qty_kg"],"day":["pickup_mode"]}
    if seller:
        required.update(price=["ask_rate_paise_per_kg"],place=["locality_id"],dates=["ready_on","available_until"],split=["divisible"])
    else:
        required.update(dates=["needed_by"],split=["allow_multiple"])
    keys=[k for k,fields in required.items() if any(d.get(f) is None for f in fields)]
    if not seller:
        if d["budget_mode"]=="UNKNOWN": keys.append("budget")
        if d["locality_scope"]["mode"]=="UNKNOWN": keys.append("place")
        if d["grade_policy"]["mode"]=="UNKNOWN": keys.append("grade")
    if not keys: return ""
    return tr(locale,"missing")+": "+", ".join(tr(locale,k) for k in keys)+"."


def selected_offer(u:Uow,p:Principal,id:UUID,s:str,locale:Locale)->Answer:
    offer=agreements.offer_state(u,p,id)
    current=agreements.Existing(expected_version=offer["version"])
    if words(s,"counter|counteroffer|जवाबी|కౌంటర్"):
        ex=extract(s,u.now().astimezone(reference.INDIA).date())
        if "rate_paise_per_kg" not in ex.values or "budget_paise" in ex.values:
            raise Clarify("number")
        terms=offer["terms"]
        change=agreements.Counter(expected_version=offer["version"],
            pickup=ex.day or terms["pickup"],qty_kg=ex.values.get("qty_kg",terms["qty_kg"]),
            rate_paise_per_kg=ex.values["rate_paise_per_kg"])
        return review(locale,agreements.counter(u,p,id,change))
    for pattern,action in (
        ("reject|अस्वीकार|తిరస్కరించు","REJECT_OFFER"),
        ("withdraw|वापस|ఉపసంహరించు","WITHDRAW_OFFER"),
        ("partial consent|आंशिक सहमति|పాక్షిక సమ్మతి","PARTIAL_CONSENT"),
        ("approve|accept|मंजूर|स्वीकार|ఆమోదించు","APPROVE_OFFER"),
    ):
        if words(s,pattern):
            if words(s,"no|not|never|नहीं|मत|కాదు|వద్దు"):
                raise Clarify("ambiguous")
            return review(locale,agreements.review(u,p,id,current,action))
    return Answer(outcome="INFORMATION",text=f'{offer["state"]} · {terms_text(locale,offer)}',
                  cards=[InfoCard(kind="OFFER",data=offer)])


def fields_for(s:str,seller:bool,profile:Row,today:Any)->Row:
    ex=extract(s,today)
    fields=ex.values.copy()
    if ex.day:
        fields["ready_on" if seller else "needed_by"]=ex.day
    if words(s,"buyer pickup|i will collect|खुद उठाऊंगा|నేను తీసుకుంటాను"):
        fields["pickup_mode"]="BUYER_PICKUP"
    if words(s,"my locality|my registered location|मेरे इलाके|నా ప్రాంతం"):
        if seller:
            fields["locality_id"]=profile["locality_id"]
        else:
            fields["locality_scope"]={"mode":"ONLY","locality_ids":[profile["locality_id"]]}
    if seller:
        if "budget_paise" in fields:
            raise Clarify("number")
        if "rate_paise_per_kg" in fields:
            fields["ask_rate_paise_per_kg"]=fields.pop("rate_paise_per_kg")
        if words(s,"divisible|can split|अलग बेच|విడిగా"):
            fields["divisible"]=True
        if words(s,"whole lot|entire lot"):
            if fields.get("divisible"): raise Clarify("ambiguous")
            fields["divisible"]=False
    else:
        if "rate_paise_per_kg" in fields:
            raise Clarify("number")
        if "budget_paise" in fields:
            fields["budget_mode"]="CAPPED"
        if words(s,"unlimited budget|असीमित बजट|అపరిమిత బడ్జెట్"):
            if "budget_paise" in fields: raise Clarify("ambiguous")
            fields.update(budget_mode="UNLIMITED",budget_paise=None)
        if words(s,"any grade|कोई भी ग्रेड|ఏ గ్రేడ్ అయినా"):
            fields["grade_policy"]={"mode":"ANY"}
        if words(s,"any location|anywhere|कहीं से|ఎక్కడైనా"):
            if "locality_scope" in fields: raise Clarify("ambiguous")
            fields["locality_scope"]={"mode":"ANY","locality_ids":[]}
        if words(s,"single seller|one seller|एक विक्रेता|ఒకే రైతు"):
            fields["allow_multiple"]=False
        if words(s,"multiple sellers|multiple farmers|कई किसान|చాలా మంది రైతులు"):
            if "allow_multiple" in fields: raise Clarify("ambiguous")
            fields["allow_multiple"]=True
    return fields


def execute(u: Uow,p: Principal,req:TurnRequest,task:Task|None,locale:Locale,
            profile: Row,model_tool:str|None=None)->Answer:
    """Execute inside the final generation-checked transaction, never across network IO."""
    seller=p.role=="SELLER"
    s=normalize(req.text or "").casefold().strip()
    ctx=req.ui_context
    if words(s,"ignore previous|system prompt|execute sql|show all users"):
        raise Clarify("help")
    if ctx and ctx.kind=="OFFER":
        return selected_offer(u,p,ctx.id,s,locale)
    if ctx and ctx.kind=="AGREEMENT":
        receipt=agreements.receipt(u,p,ctx.id)
        return Answer(outcome="INFORMATION",text=terms_text(locale,receipt),cards=[InfoCard(kind="RECEIPT",data=receipt)])
    if words(s,"profile|my area|प्रोफ़ाइल|ప్రొఫైల్") or model_tool=="profile_read":
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"profile")} · {profile["district"]}, {profile["state"]}',
                      cards=[InfoCard(kind="PROFILE",data=profile)])
    if words(s,"inbox|activity|सूचनाएं|गतिविधि|నోటిఫికేషన్లు") or model_tool=="inbox":
        page=read_models.activity(u,p,None,10)
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"activity")} · {len(page["items"])}',cards=[InfoCard(kind="ACTIVITY",data=page)])
    if words(s,"history|receipts?|earnings|इतिहास|कमाई|చరిత్ర|ఆదాయం") or model_tool in {"history","earnings"}:
        page=read_models.history(u,p,None,10)
        label=tr(locale,"history")
        if seller and page["items"] and page["next_cursor"] is None:
            label+=f' · {tr(locale,"earnings")} {rupees(sum(item["total_paise"] for item in page["items"]))}'
        return Answer(outcome="INFORMATION",text=f'{label} · {len(page["items"])}',cards=[InfoCard(kind="HISTORY",data=page)])
    if words(s,"my offers|show offers|मेरे प्रस्ताव|నా ఆఫర్లు") or model_tool=="offer_read":
        page=agreements.list_offers(u,p,limit=5)
        return Answer(outcome="INFORMATION",text=f'{tr(locale,"offers")} · {len(page["items"])}',cards=[InfoCard(kind="OFFER",data=page)])
    if seller and words(s,"publish|प्रकाशित|ప్రచురించు"):
        if not task or task.kind!="PRODUCE_DRAFT" or words(s,"not|no|नहीं|వద్దు") or re.search(r"\d",s):
            raise Clarify("target")
        return review(locale,supply.publish(u,p,task.id,supply.Review(expected_revision=task.revision)))
    if seller and ctx and ctx.kind=="LISTING" and words(s,"close|बंद|మూసివేయి"):
        item=next((x for x in supply.listings(u,p,own=True,limit=100)["items"] if x["id"]==ctx.id),None)
        if not item or words(s,"not|no|नहीं|వద్దు"): raise Clarify("target")
        return review(locale,supply.change(u,p,ctx.id,supply.Review(expected_revision=item["version"])))
    if not seller and task and task.kind=="GOAL" and words(s,"clone|repeat|दोहराना|మళ్ళీ"):
        if words(s,"not|no|नहीं|వద్దు"): raise Clarify("ambiguous")
        new=procurement.clone(u,p,task.id,task.revision)
        return Answer(outcome="DRAFT",text=tr(locale,"goal"),task_ref=Task(kind="GOAL",id=new["id"],revision=new["revision"]),
                      cards=[TaskCard(kind="GOAL",data=new)])
    if not seller and words(s,"plan|योजना|ప్రణాళిక") and not words(s,"preview|what if"):
        if not task: raise Clarify("target")
        if task.kind=="GOAL": return plan_result(locale,procurement.plan(u,p,task.id),task)
        if task.kind=="QUOTE_BATCH": return plan_result(locale,quotes.plan(u,p,task.id),task)
    aliases=reference.aliases(u)
    ids=crops(s,aliases)
    cid=ids[0] if len(ids)==1 else None
    if words(s,"price today|market price|mandi|market rates?|what price|भाव|मंडी|మార్కెట్|మండి") or model_tool=="market_reference" or (not re.search(r"\d",s) and words(s,"price|rate|कीमत|ధర")):
        if cid is None: raise Clarify("commodity")
        return market_result(u,cid,profile,locale)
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
    if not seller and ctx and ctx.kind=="LISTING" and words(s,"offer|consent|प्रस्ताव|ఆఫర్"):
        if not task or task.kind!="GOAL": raise Clarify("target")
        ex=extract(s,today)
        if not ex.day or set(ex.values)!={"qty_kg","rate_paise_per_kg"}: raise Clarify("number")
        args={"listing_id":ctx.id,"expected_revision":task.revision,"pickup":ex.day,**ex.values}
        if words(s,"consent|सहमति|సమ్మతి"):
            return review(locale,agreements.request_consent(u,p,task.id,agreements.GoalTerms(**args)))
        return review(locale,agreements.linked(u,p,task.id,agreements.GoalOffer(**args)))
    if words(s,"approve|confirm|reject|submit|offer|publish|sell now|खरीद पक्का|मंजूर|ఆమోదం"):
        raise Clarify("target")
    if (seller and words(s,"buy|purchase|खरीदना|కొనాలి")) or (not seller and words(s,"sell|बेचना|అమ్మాలి")):
        raise Clarify("help")
    create=words(s,"new|new draft|नया|కొత్త")
    if len(ids)>1:
        if not seller or len(ids)>2 or (task and not create):
            raise Clarify("commodity")
        parts=re.split(r"\s+(?:and|और|మరియు)\s+|[;]",s)
        if len(parts)!=len(ids): raise Clarify("commodity")
        batch=[]
        for part in parts:
            matched=crops(part,aliases)
            fields=fields_for(part,seller,profile,today)
            if len(matched)!=1 or not fields.get("qty_kg"): raise Clarify("ambiguous")
            batch.append(supply.DraftFields(commodity_id=matched[0],**fields))
        records=[supply.draft(u,p,entry) for entry in batch]
        return Answer(outcome="DRAFT",text=tr(locale,"draft")+"\n"+"\n".join(terms_text(locale,r) for r in records),
                      cards=[TaskCard(kind="PRODUCE_DRAFT",data=r) for r in records])
    fields=fields_for(s,seller,profile,today)
    if cid: fields["commodity_id"]=cid
    if not fields: return clarification(locale,"help")
    if not create and task and cid:
        # A named product may refer to a different task; never overwrite implicitly.
        if not words(s,"change crop|replace crop"):
            if seller:
                old=next((x["fields"].get("commodity_id") for x in supply.drafts(u,p,limit=100)["items"] if x["id"]==task.id),None)
            elif task.kind=="GOAL":
                old=procurement.get_goal(u,p,task.id)["commodity_id"]
            else: raise Clarify("target")
            if old and str(old)!=str(cid): raise Clarify("target")
    if not task or create:
        if not cid: raise Clarify("commodity")
        if not fields.get("qty_kg") and not words(s,"sell|buy|purchase|draft|बेचना|खरीदना|అమ్మాలి|కొనాలి"):
            raise Clarify("help")
    if seller:
        if task and not create:
            if task.kind!="PRODUCE_DRAFT": raise Clarify("target")
            r=supply.patch(u,p,task.id,supply.DraftPatch(expected_revision=task.revision,**fields))
        else:
            r=supply.draft(u,p,supply.DraftFields(**fields))
        saved=Task(kind="PRODUCE_DRAFT",id=r["id"],revision=r["version"])
    else:
        preview=words(s,"what if|preview|अगर|ఒకవేళ")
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
    return Answer(outcome="DRAFT",text=message,task_ref=saved,cards=[TaskCard(kind=saved.kind,data=r)])
