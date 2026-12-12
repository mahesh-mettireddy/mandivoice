"""Synthetic account and stock flow through the real PostgreSQL HTTP boundary."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import secrets

from fastapi.testclient import TestClient
from bootstrap.app import app

def test_listing_and_bilateral_commit(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE","0")
    headers={"Origin":"http://127.0.0.1"}
    seller=TestClient(app,base_url="http://127.0.0.1",client=("127.0.0.1",50000),headers=headers)
    buyer=TestClient(app,base_url="http://127.0.0.1",client=("127.0.0.1",50000),headers=headers)
    other=TestClient(app,base_url="http://127.0.0.1",client=("127.0.0.1",50000),headers=headers)

    def invoke(client,path,body=None,**kwargs):
        if body is None:
            r=client.get("/api/v1"+path,**kwargs)
        else:
            r=client.post("/api/v1"+path,json=body,**kwargs)
        assert r.status_code==200,(path,r.status_code,r.text)
        return r.json()

    for client,role in ((seller,"SELLER"),(buyer,"BUYER"),(other,"BUYER")):
        actor=invoke(client,"/auth/register",{"username":"int_"+uuid4().hex,"password":secrets.token_urlsafe(20),
            "role":role,"language":"en","display_name":"Synthetic integration", "declared_locality":{
                "pin":"999999","office_name":"Fictional ward","district":"Integration district","state":"Synthetic",
                "confirmed":True}})
        client.headers["X-CSRF-Token"]=actor["csrf"]
    locality=invoke(seller,"/me")["locality_id"]
    commodity=invoke(seller,"/commodities?query=tomato")["items"][0]["id"]
    ready=datetime.now(timezone.utc)+timedelta(days=1)
    fields={"commodity_id":commodity,"locality_id":locality,"pickup_mode":"BUYER_PICKUP",
            "ready_on":ready.date().isoformat(),"available_until":(ready+timedelta(days=3)).isoformat(),
            "qty_kg":230,"ask_rate_paise_per_kg":1267,"divisible":True}
    key=uuid4().hex
    draft=invoke(seller,"/seller/drafts",fields,headers={"Idempotency-Key":key})
    assert invoke(seller,"/seller/drafts",fields,headers={"Idempotency-Key":key})["id"]==draft["id"]
    publish=invoke(seller,f"/seller/drafts/{draft['id']}/publication-review",{"expected_revision":draft["version"]})

    def decide(client,view,key=None):
        return invoke(client,f"/proposals/{view['id']}/decision",{"decision":"APPROVE","expected_hash":view["hash"]},
                      headers={"Idempotency-Key":key or uuid4().hex})

    assert buyer.get(f"/api/v1/proposals/{publish['id']}").status_code==404
    listing=decide(seller,publish)["recorded_action_outcome"]["listing_id"]
    history="/history/timeline?category=DECISION"
    assert [r["id"] for r in invoke(seller,history)["items"]].count(publish["id"])==1
    assert not invoke(buyer,history)["items"]
    assert invoke(buyer,f"/marketplace/listings?locality_id={locality}")["items"]
    submitted=invoke(buyer,"/offers/standalone-review",{"listing_id":listing,"independent":True,
        "qty_kg":30,"rate_paise_per_kg":1259,"pickup":ready.date().isoformat()})
    offer=decide(buyer,submitted)["current_offer_state"]
    assert other.get(f"/api/v1/offers/{offer['id']}").status_code==404
    path=f"/offers/{offer['id']}/approval-review"
    buy=invoke(buyer,path,{"expected_version":offer["version"]})
    sell=invoke(seller,path,{"expected_version":offer["version"]})
    first_key=uuid4().hex
    assert decide(buyer,buy,first_key)["recorded_action_outcome"]["status"]=="PENDING_OTHER_PARTY"
    completion=decide(seller,sell)
    agreement_id=completion["agreement_id"]
    assert agreement_id
    replay=decide(buyer,buy,first_key)
    assert replay["recorded_action_outcome"]["status"]=="PENDING_OTHER_PARTY"
    assert replay["agreement_id"]==agreement_id
    assert other.get(f"/api/v1/agreements/{agreement_id}").status_code==404
    receipt=invoke(buyer,f"/agreements/{agreement_id}")
    assert receipt["terms"]["qty_kg"]==30 and receipt["terms"]["total_paise"]==37770
    rows=invoke(seller,"/seller/listings")["items"]
    assert next(r for r in rows if r["id"]==listing)["remaining_qty_kg"]==200
