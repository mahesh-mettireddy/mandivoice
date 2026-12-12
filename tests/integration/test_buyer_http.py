"""Fictional accounts through C1 HTTP, backed by PostgreSQL. No providers."""

from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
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
    client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000), headers={"Origin": "http://127.0.0.1"})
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
    assert "budget" not in str(public) and goal["id"] not in str(public)
    assert call(buyer, path + "/progress")["remaining_qty_kg"] == 500
    for person in [first, buyer]:
        decide(person, call(person, target + "/approval-review", {"expected_version": public["version"]}))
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
