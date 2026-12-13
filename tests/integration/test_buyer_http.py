"""Fictional accounts through C1 HTTP, backed by PostgreSQL. No providers."""

from datetime import UTC, datetime, timedelta
from secrets import randbelow, token_urlsafe
from uuid import uuid4

from fastapi.testclient import TestClient

from bootstrap.app import app


def call(client, path, body=None, *, edit=False, status=200, key=None):
    if body is None:
        response = client.get("/api/v1" + path)
    else:
        send = client.patch if edit else client.post
        response = send("/api/v1" + path, json=body, headers={"Idempotency-Key": key or uuid4().hex})
    assert response.status_code == status, (path, response.status_code, response.text)
    return response.json()


def account(role):
    peer = f"127.{1 + randbelow(250)}.{randbelow(255)}.{1 + randbelow(254)}"
    client = TestClient(app, base_url="http://127.0.0.1", client=(peer, 50000), headers={"Origin": "http://127.0.0.1"})
    user = call(
        client,
        "/auth/register",
        {
            "username": "tests_" + uuid4().hex,
            "password": token_urlsafe(25),
            "role": role,
            "display_name": "Synthetic procurement",
            "language": "en",
            "declared_locality": {
                "pin": "999999",
                "office_name": "Synthetic office",
                "district": "Test district",
                "state": "Synthetic",
                "confirmed": True,
            },
        },
    )
    client.headers["X-CSRF-Token"] = user["csrf"]
    return client, user


def decide(client, proposal, decision="APPROVE"):
    return call(
        client,
        f"/proposals/{proposal['id']}/decision",
        {"decision": decision, "expected_hash": proposal["hash"]},
    )["recorded_action_outcome"]


def test_procurement_recovery_privacy_commit_and_demand(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    buyer, _ = account("BUYER")
    outsider, _ = account("BUYER")
    commodity = call(buyer, "/commodities?query=tomato")["items"][0]["id"]
    ready = datetime.now(UTC) + timedelta(days=2)
    expiry = (ready + timedelta(days=2)).isoformat()
    pickup = ready.date().isoformat()
    sellers = []
    for qty, rate in [(300, 2500), (200, 2600), (200, 2700)]:
        seller, who = account("SELLER")
        fields = {
            "commodity_id": commodity,
            "locality_id": who["locality_id"],
            "ready_on": pickup,
            "available_until": expiry,
            "qty_kg": qty,
            "ask_rate_paise_per_kg": rate,
            "divisible": True,
            "pickup_mode": "BUYER_PICKUP",
        }
        d = call(seller, "/seller/drafts", fields)
        proposal = call(seller, f"/seller/drafts/{d['id']}/publication-review", {"expected_revision": 1})
        listing = decide(seller, proposal)["listing_id"]
        sellers.append((seller, who["id"], listing))
    first, seller_a, listing_a = sellers[0]
    call(buyer,"/seller/earnings",status=403)
    assert call(first,"/seller/earnings")==dict(agreements=0,agreed_kg=0,agreed_paise=0,
                                               unsold_kg=300,indicative_paise=750000)
    seller_c = sellers[2][1]
    ids = [item[1] for item in sellers]
    fields = {
        "commodity_id": commodity,
        "qty_kg": 500,
        "pickup_mode": "BUYER_PICKUP",
        "locality_scope": {"mode": "ANY"},
        "grade_policy": {"mode": "ANY"},
        "needed_by": pickup,
        "allow_multiple": True,
        "budget_mode": "CAPPED",
        "budget_paise": 1300000,
        "supplier_mode": "ONLY",
        "supplier_ids": ids,
        "status": "ACTIVE",
    }
    creation_key = uuid4().hex
    goal = call(buyer, "/buyer/goals", fields, key=creation_key)
    assert call(buyer, "/buyer/goals", fields, key=creation_key)["id"] == goal["id"]
    path = f"/buyer/goals/{goal['id']}"
    call(outsider, path, status=404)
    call(first, path, status=403)
    call(buyer, "/buyer/goals", {**fields, "budget_mode": "UNKNOWN", "budget_paise": None}, status=422)
    assert call(buyer, path + "/plan", {})["total_paise"] == 1270000
    change = {"supplier_ids": [seller_a, seller_c]}
    a = call(buyer, path + "/recovery-preview", {"expected_revision": 1, "patch": change})
    assert a["total_paise"] == 1290000
    assert a["read_only"] is True and a["additional_budget_completes_goal"] is True
    assert call(buyer, path)["revision"] == 1
    change.update(expected_revision=1, budget_paise=1280000)
    call(buyer, path, change, edit=True)
    call(buyer, path, change, edit=True, status=409)
    r = call(buyer, path + "/plan", {})
    assert (r["qty_kg"], r["total_paise"], r["extra_budget_paise"]) == (496, 1279200, 10000)
    assert [x["seller_id"] for x in r["selected"]] == [seller_a, seller_c]
    terms = {
        "listing_id": listing_a,
        "qty_kg": 300,
        "rate_paise_per_kg": 2500,
        "pickup": pickup,
        "expected_revision": 2,
    }
    consent = decide(buyer, call(buyer, path + "/partial-consent-review", terms))
    result = decide(
        buyer, call(buyer, path + "/offer-review", {**terms, "consent_id": consent["consent_id"]})
    )
    target = "/offers/" + str(result["offer_id"])
    public = call(first, target)
    from adapters import wishu_http
    monkeypatch.setattr(wishu_http.gateway,"models",())
    selected=dict(kind="OFFER",id=result["offer_id"],version=public["version"])
    def compare_offer():
        return call(first,"/wishu/turn",dict(client_turn_id=str(uuid4()),modality="TEXT",
                    text="Compare expenses ₹0 versus ₹26 per kg",ui_context=selected))
    assert compare_offer()["cards"][0]["data"]["difference_paise"]==30000
    selected["version"]+=1
    assert not compare_offer()["cards"]
    assert call(first,target)==public
    assert "budget" not in str(public) and goal["id"] not in str(public)
    assert call(buyer, path + "/progress")["remaining_qty_kg"] == 500
    for person in [first, buyer]:
        decide(person, call(person, target + "/approval-review", {"expected_version": public["version"]}))
    assert call(first,"/seller/earnings")==dict(agreements=1,agreed_kg=300,agreed_paise=750000,
                                               unsold_kg=0,indicative_paise=0)
    progress = call(buyer, path + "/progress")
    assert progress["remaining_qty_kg"] == 200 and progress["remaining_budget_paise"] == 530000
    call(buyer, path, {"expected_revision": 2, "qty_kg": 299}, edit=True, status=409)
    call(buyer, path, {"expected_revision": 2, "budget_paise": 749999}, edit=True, status=409)
    repeat = call(buyer, path + "/clone", {"expected_revision": 2})
    assert repeat["status"] == "DRAFT" and repeat["id"] != goal["id"]
    assert (
        repeat["needed_by"] is None
        and repeat["budget_mode"] == "UNKNOWN"
        and set(repeat["supplier_ids"]) == {seller_a, seller_c}
    )
    public_fields = {
        k: fields[k] for k in ("commodity_id", "qty_kg", "locality_scope", "needed_by", "pickup_mode")
    }
    public_fields["expires_at"] = expiry
    call(buyer, "/buyer/demand-review", {**public_fields, "budget_paise": 12345}, status=422)
    demand = call(buyer, "/buyer/demand-review", public_fields)
    assert call(buyer, "/buyer/demands")["items"] == []
    did = decide(buyer, demand)["demand_id"]
    listing = next(d for d in call(sellers[2][0], "/seller/opportunities")["items"] if d["id"] == did)
    assert not {"buyer_id", "budget_paise", "goal_id", "supplier_ids"} & set(listing)
    call(outsider, f"/demands/{did}/close-review", {"expected_revision": 1}, status=404)
    close = call(buyer, f"/demands/{did}/close-review", {"expected_revision": 1})
    assert decide(buyer, close)["status"] == "CLOSED"
    assert did not in str(call(first, "/marketplace/demands"))


def test_quote_private_and_non_executable(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    buyer, _ = account("BUYER")
    other, _ = account("BUYER")
    commodity = call(buyer, "/commodities?query=tomato")["items"][0]["id"]
    row = {"supplier_label": "Fictional seller", "qty_kg": 123, "rate_paise_per_kg": 1111, "divisible": True}
    fields = {
        "commodity_id": commodity,
        "qty_kg": 100,
        "budget_mode": "UNLIMITED",
        "allow_multiple": False,
        "rows": [row, {**row, "supplier_label": "Unconfirmed", "rate_paise_per_kg": 1}],
    }
    batch = call(buyer, "/buyer/quotes", fields)
    path = "/buyer/quotes/" + batch["id"]
    call(other, path, status=404)
    call(buyer, path + "/plan", {}, status=409)
    row_id = batch["rows"][0]["id"]
    call(buyer, path + "/confirm", {"row_ids": [row_id], "expected_version": 1})
    plan = call(buyer, path + "/plan", {})
    assert plan["total_paise"] == 111100 and plan["selected"][0]["quote_id"] == row_id
    assert plan["executable"] is False and plan["inventory_kind"] == "QUOTE"
    assert "listing_id" not in plan["selected"][0]
    call(
        buyer,
        "/offers/standalone-review",
        {
            "listing_id": row_id,
            "independent": True,
            "qty_kg": 1,
            "rate_paise_per_kg": 1111,
            "pickup": (datetime.now(UTC).date() + timedelta(days=2)).isoformat(),
        },
        status=404,
    )
    call(buyer, path, {**fields, "expected_version": 2}, edit=True)
    call(buyer, path + "/plan", {}, status=409)


def test_public_demand_wishu_requires_own_review_and_public_fields(monkeypatch):
    from adapters import wishu_http
    monkeypatch.setenv("APP_ENV","local")
    monkeypatch.setenv("COOKIE_SECURE","0")
    monkeypatch.setattr(wishu_http.gateway,"models",())
    buyer,_ = account("BUYER")
    seller,_ = account("SELLER")
    today=datetime.now(UTC).date()
    end=today+timedelta(days=2)
    text=f"Publish public demand Tomato 27 kg any location buyer pickup needed by {end} publish through {end}"
    def turn(actor,message):
        return call(actor,"/wishu/turn",{"client_turn_id":str(uuid4()),"modality":"TEXT","text":message})
    for actor,message in [(buyer,"do not "+text),(buyer,text+" budget ₹200"),(seller,text),(buyer,"publish public demand")]:
        assert turn(actor,message)["outcome"]!="APPROVAL_REQUIRED"
    assert call(buyer,"/buyer/demands")["items"]==[]
    result=turn(buyer,text)
    assert result["outcome"]=="APPROVAL_REQUIRED"
    proposal=result["cards"][0]["data"]
    assert proposal["action"]=="PUBLISH_DEMAND"
    assert not {"budget_paise","goal_id","supplier_ids","buyer_id"} & proposal["canonical_display"].keys()
    assert decide(buyer,proposal,"REJECT")["status"]=="REJECTED"
    assert call(buyer,"/buyer/demands")["items"]==[]
    published=decide(buyer,turn(buyer,text)["cards"][0]["data"])
    item=call(buyer,"/buyer/demands")["items"][0]
    assert item["id"]==published["demand_id"] and item["qty_kg"]==27
    assert call(buyer,"/buyer/demands?commodity_id="+str(uuid4()))["items"]==[]
    assert item["id"] not in str(call(seller,"/seller/opportunities"))
    url=f"/demands/{item['id']}/close-review"
    call(buyer,url,{"expected_revision":2},status=409)
    close=call(buyer,url,{"expected_revision":1})
    assert decide(buyer,close)["status"]=="CLOSED"


def test_quote_wishu_unknowns_revision_confirmation_and_discard(monkeypatch):
    from adapters import wishu_http
    monkeypatch.setenv("APP_ENV","local")
    monkeypatch.setenv("COOKIE_SECURE","0")
    monkeypatch.setattr(wishu_http.gateway,"models",())
    buyer,_=account("BUYER")
    other,_=account("BUYER")
    def say(text):
        return call(buyer,"/wishu/turn",{"client_turn_id":str(uuid4()),"modality":"TEXT","text":text})
    first=say("Private quote Tomato 28 kg at ₹23.08 per kg from Green Valley")
    assert first["cards"][0]["kind"]=="QUOTE_BATCH"
    batch=first["cards"][0]["data"]
    assert batch["allow_multiple"] is None and batch["budget_mode"]=="UNKNOWN"
    item=batch["rows"][0]
    assert item["divisible"] is None and item["rate_paise_per_kg"]==2308
    path="/buyer/quotes/"+batch["id"]
    call(buyer,path+"/confirm",{"expected_version":1,"row_ids":[item["id"]]},status=422)
    second=say("Add private quote Tomato 31 kg at ₹25 per kg whole lot from Orchard")
    updated=second["cards"][0]["data"]
    assert len(updated["rows"])==2 and updated["rows"][1]["divisible"] is False
    assert updated["rows"][0]["divisible"] is None
    assert say("offer 31 kg at ₹25 per kg")["outcome"]=="CLARIFICATION"
    rows=[{k:r[k] for k in ("supplier_label","divisible","qty_kg","rate_paise_per_kg")} for r in updated["rows"]]
    rows[0]["divisible"]=True
    data={"commodity_id":batch["commodity_id"],"qty_kg":40,"rows":rows,"allow_multiple":True,"budget_mode":"UNLIMITED"}
    changed=call(buyer,path,{**data,"expected_version":2},edit=True)
    for version,row in enumerate(changed["rows"],start=3):
        confirmed=call(buyer,path+"/confirm",{"expected_version":version,"row_ids":[row["id"]]})
    assert all(r["confirmed"] for r in confirmed["rows"])
    call(buyer,path+"/plan?expected_version=4",{},status=409)
    plan=say("quote plan")["cards"][0]["data"]
    assert plan["version"]==5 and plan["batch_id"]==batch["id"] and plan["qty_kg"]==28
    assert plan["total_paise"]==64624 and plan["shortage_kg"]==12
    assert plan["considered"][1]["reason"]=="FIXED_PACK"
    call(other,path+"/discard",{"expected_version":5},status=404)
    call(buyer,path+"/discard",{"expected_version":4},status=409)
    assert call(buyer,path+"/discard",{"expected_version":5})["status"]=="DISCARDED"
    call(buyer,path,status=404)
    assert call(buyer,"/wishu/tasks")["active_task"] is None


def test_wishu_earnings_and_comparison(monkeypatch):
    from adapters import wishu_http
    monkeypatch.setenv("COOKIE_SECURE","0")
    monkeypatch.setattr(wishu_http.gateway,"models",())
    seller,_=account("SELLER")
    buyer,_=account("BUYER")

    def say(client,text):
        return call(client,"/wishu/turn",{"client_turn_id":str(uuid4()),"modality":"TEXT","text":text})

    report=say(seller,"My earnings")["cards"][0]["data"]
    assert report==call(seller,"/seller/earnings")
    assert not say(buyer,"My earnings")["cards"]
    text="Compare 10 kg at ₹2.50 per kg expenses ₹30 versus ₹3 per kg expenses ₹0"
    values=say(seller,text)["cards"][0]["data"]
    assert (values["net_paise"],values["adjusted_difference_paise"])==(-500,3500)
    buyer_values=say(buyer,text.split(" expenses ₹0")[0])["cards"][0]["data"]
    assert buyer_values["expenditure_paise"]==5500
    assert buyer_values["alternative"]["expenditure_paise"] is None
    assert buyer_values["adjusted_difference_paise"] is None
    assert not say(seller,text+" versus ₹4 per kg")["cards"]
    assert not say(seller,text.replace("₹3 per","5 kg at ₹3 per"))["cards"]
    assert call(seller,"/seller/earnings")==report


def test_wishu_partial_requires_two_explicit_reviews(monkeypatch):
    from adapters import wishu_http
    monkeypatch.setenv("COOKIE_SECURE","0")
    monkeypatch.setattr(wishu_http.gateway,"models",())
    seller,who=account("SELLER")
    buyer,_=account("BUYER")
    crop=call(seller,"/commodities?query=tomato")["items"][0]["id"]
    ready=datetime.now(UTC)+timedelta(days=2)
    pickup=ready.date().isoformat()
    draft=call(seller,"/seller/drafts",dict(commodity_id=crop,locality_id=who["locality_id"],
       qty_kg=29,ask_rate_paise_per_kg=2050,divisible=True,pickup_mode="BUYER_PICKUP",
       ready_on=pickup,available_until=(ready+timedelta(days=3)).isoformat()))
    listing=decide(seller,call(seller,f"/seller/drafts/{draft['id']}/publication-review",
                              {"expected_revision":1}))["listing_id"]
    def say(message,ctx=None):
        return call(buyer,"/wishu/turn",dict(client_turn_id=str(uuid4()),text=message,modality="TEXT",ui_context=ctx))
    assert say(f"Buy Tomato 51 kg budget ₹1200 needed by {pickup} buyer pickup any grade any location multiple sellers")["outcome"]=="DRAFT"
    goal=say("activate goal any supplier")["cards"][0]["data"]
    scope=dict(kind="LISTING",id=listing,version=1)
    terms=f" 29 kg at ₹20.50 per kg pickup {pickup}"
    assert say("offer"+terms,scope)["error_code"]=="CONSENT_REQUIRED"
    assert not say("consent and offer"+terms,scope)["cards"]
    consent=say("partial consent"+terms,scope)["cards"][0]["data"]
    assert consent["action"]=="PARTIAL_CONSENT"
    grant=decide(buyer,consent)
    assert grant["status"]=="CONSENT_GRANTED"
    for changed in (terms.replace("20.50","20.51"),terms.replace("29 kg","28 kg")):
        assert not say("offer"+changed,scope)["cards"]
    assert not say("offer"+terms,{**scope,"version":2})["cards"]
    offer=say("offer"+terms,scope)["cards"][0]["data"]
    assert offer["action"]=="SUBMIT_OFFER" and offer["canonical_display"]["consent_id"]==grant["consent_id"]
    assert not call(seller,"/offers")["items"]
    result=decide(buyer,offer)
    other=call(seller,"/offers/"+result["offer_id"])
    assert other["state"]=="OPEN" and grant["consent_id"] not in str(other)
    assert not say("offer"+terms,scope)["cards"]
    assert call(buyer,f"/buyer/goals/{goal['id']}/progress")["remaining_qty_kg"]==51


def test_f5_stock_budget_errors_and_f6_sold_out_cancels_competing_offer(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    seller, who = account("SELLER")
    buyer1, _ = account("BUYER")
    buyer2, _ = account("BUYER")
    crop = call(seller, "/commodities?query=tomato")["items"][0]["id"]
    ready = datetime.now(UTC) + timedelta(days=2)
    pickup = ready.date().isoformat()
    draft = call(
        seller,
        "/seller/drafts",
        dict(
            commodity_id=crop,
            locality_id=who["locality_id"],
            qty_kg=100,
            ask_rate_paise_per_kg=3000,
            divisible=True,
            pickup_mode="BUYER_PICKUP",
            ready_on=pickup,
            available_until=(ready + timedelta(days=3)).isoformat(),
        ),
    )
    listing = decide(
        seller,
        call(seller, f"/seller/drafts/{draft['id']}/publication-review", {"expected_revision": 1}),
    )["listing_id"]

    # F5a: Over-stock request reports INSUFFICIENT_STOCK and remaining stock.
    overstock = call(
        buyer1,
        "/offers/standalone-review",
        {"listing_id": listing, "independent": True, "qty_kg": 150, "rate_paise_per_kg": 3000, "pickup": pickup},
        status=409,
    )
    assert overstock["code"] == "INSUFFICIENT_STOCK" and overstock["available_qty_kg"] == 100

    # F5b: Over-budget request reports BUDGET_EXCEEDED and remaining budget for buyer only.
    goal = call(
        buyer1,
        "/buyer/goals",
        {
            "commodity_id": crop,
            "qty_kg": 100,
            "budget_mode": "CAPPED",
            "budget_paise": 100000,
            "locality_scope": {"mode": "ANY", "locality_ids": []},
            "needed_by": pickup,
            "pickup_mode": "BUYER_PICKUP",
            "grade_policy": {"mode": "ANY"},
            "allow_multiple": True,
            "supplier_mode": "ANY",
            "status": "ACTIVE",
        },
    )
    overcap = call(
        buyer1,
        f"/buyer/goals/{goal['id']}/partial-consent-review",
        {"listing_id": listing, "expected_revision": 1, "qty_kg": 34, "rate_paise_per_kg": 3000, "pickup": pickup},
        status=409,
    )
    assert overcap["code"] == "BUDGET_EXCEEDED" and overcap["remaining_budget_paise"] == 100000
    assert "budget" not in str(call(seller, "/offers"))

    # F6: Two competing full-lot offers; winning commit transitions loser to terminal CANCELLED.
    o1 = decide(
        buyer1,
        call(
            buyer1,
            "/offers/standalone-review",
            {"listing_id": listing, "independent": True, "qty_kg": 100, "rate_paise_per_kg": 3000, "pickup": pickup},
        ),
    )["offer_id"]
    o2 = decide(
        buyer2,
        call(
            buyer2,
            "/offers/standalone-review",
            {"listing_id": listing, "independent": True, "qty_kg": 100, "rate_paise_per_kg": 3000, "pickup": pickup},
        ),
    )["offer_id"]
    decide(buyer1, call(buyer1, f"/offers/{o1}/approval-review", {"expected_version": 1}))
    decide(buyer2, call(buyer2, f"/offers/{o2}/approval-review", {"expected_version": 1}))
    win = decide(seller, call(seller, f"/offers/{o1}/approval-review", {"expected_version": 1}))
    assert win["status"] == "COMMITTED"

    loser_buyer = call(buyer2, f"/offers/{o2}")
    loser_seller = call(seller, f"/offers/{o2}")
    for view in (loser_buyer, loser_seller):
        assert view["state"] == "CANCELLED"
        assert not any(view[k] for k in ("can_approve", "can_counter", "can_reject", "can_withdraw"))
    call(buyer2, f"/offers/{o2}/withdraw-review", {"expected_version": loser_buyer["version"]}, status=409)

    # F5c: Offer against sold-out lot reports INSUFFICIENT_STOCK with 0 kg available.
    sold_out = call(
        buyer2,
        "/offers/standalone-review",
        {"listing_id": listing, "independent": True, "qty_kg": 1, "rate_paise_per_kg": 3000, "pickup": pickup},
        status=409,
    )
    assert sold_out["code"] == "INSUFFICIENT_STOCK" and sold_out["available_qty_kg"] == 0
