"""The Voice-to-Deal marketplace flow over REST with two independent users (requirements §16, TC-E2E-01 service level)."""
import hashlib

LISTING = {"commodity": "Tomato", "quantity": {"value": 500, "unit": "kg"}, "ask_price": {"value": 22, "per": "kg"}, "state": "Telangana", "district": "Hyderabad"}


def publish(a, body=None):
    d = a.post("/api/listings", body or LISTING).json()
    card = a.post(f"/api/listings/{d['id']}/publish-proposal").json()["card"]
    r = a.approve(card, acknowledge_price_warning=True)
    assert r.status_code == 200, r.text
    return d["id"]


def offer_flow(a, b, lid, price=20, qty=500):
    od = b.post("/api/offers/draft", {"listing_id": lid, "quantity": {"value": qty, "unit": "kg"}, "price": {"value": price, "per": "kg"}}).json()
    card = b.post(f"/api/offers/{od['id']}/propose").json()["card"]
    assert b.approve(card).status_code == 200
    return od["id"]


def test_empty_start_and_empty_marketplace(users):
    a, b = users
    assert a.get("/api/listings/mine").json()["listings"] == []
    r = b.get("/api/sellers", params={"commodity": "Tomato", "state": "Telangana", "district": "Hyderabad"}).json()
    assert r["ok"] if "ok" in r else True
    assert r["candidates"] == [] and r["only_own_match"] is False  # empty marketplace is a normal state (R-ZMD-02)


def test_full_deal_with_consent_and_receipts(users):
    a, b = users
    a.patch("/api/me", {"contact_phone": "98765 43210"})
    b.patch("/api/me", {"contact_phone": "9123456789"})
    lid = publish(a)
    found = b.get("/api/sellers", params={"commodity": "Tomato", "state": "Telangana", "district": "Hyderabad"}).json()["candidates"]
    assert [c["listing_id"] for c in found] == [lid] and found[0]["score"] > 0
    v1 = offer_flow(a=a, b=b, lid=lid, price=20)
    inbox = a.get("/api/inbox").json()
    assert len(inbox["offers_to_me"]) == 1 and inbox["offers_to_me"][0]["price_paise_per_kg"] == 2000
    card = a.post(f"/api/offers/{v1}/counter", {"price": {"value": 21, "per": "kg"}}).json()["card"]
    assert a.approve(card).status_code == 200
    chain = a.get(f"/api/offers/{v1}/chain").json()["chain"]
    assert [o["version"] for o in chain] == [1, 2] and chain[0]["status"] == "COUNTERED" and chain[1]["status"] == "OPEN"
    v2 = chain[1]["id"]
    # B accepts v2 and prepares the trade; B consents to share the exact number shown on the card
    acc = b.post(f"/api/offers/{v2}/accept").json()["card"]
    assert acc["data"]["contact"]["phone"] == "+919123456789"
    res = b.approve(acc, share_contact=True, shown_phone_hash=acc["data"]["contact"]["phone_hash"])
    assert res.status_code == 200, res.text
    tr = res.json()["result"]
    assert tr["status"] == "PENDING" and tr["terms"]["total_paise"] == 1_050_000 and tr["approved_by_me"] and not tr["approved_by_other"]
    # A approves identical terms without sharing a number
    r = a.post(f"/api/trades/{tr['id']}/approve", {"terms_hash": tr["terms_hash"], "share_contact": False})
    assert r.status_code == 200 and r.json()["status"] == "COMMITTED"
    # inventory and receipt
    assert a.get("/api/listings/mine").json()["listings"][0]["status"] == "SOLD_OUT"
    ra = a.get(f"/api/receipts/{r.json()['receipt_id']}").json()
    rb = b.get(f"/api/receipts/{r.json()['receipt_id']}").json()
    assert ra["receipt_no"] == rb["receipt_no"] == 1
    assert ra["counterparty_phone"] == "+919123456789"  # B consented
    assert rb["counterparty_phone"] is None  # A did not consent (R-TRD-11.3)
    assert "phone" not in ra["me"]
    # both can retrieve history; confirmations were announced in each user's language
    assert a.get("/api/history").json()["trades"][0]["status"] == "COMMITTED" == b.get("/api/history").json()["trades"][0]["status"]
    since = "2000-01-01T00:00:00.000Z"
    ma = [m for m in a.get("/api/inbox", params={"since": since}).json()["new_messages"] if m["template_id"] == "trade_committed"]
    mb = [m for m in b.get("/api/inbox", params={"since": since}).json()["new_messages"] if m["template_id"] == "trade_committed"]
    assert ma and mb and ma[0]["text"] != mb[0]["text"]  # Telugu vs Hindi
    assert "9876543210" not in ma[0]["text"] + mb[0]["text"]
    # repeating the approval returns the same committed state; no second receipt or decrement
    again = a.post(f"/api/trades/{tr['id']}/approve", {"terms_hash": tr["terms_hash"]})
    assert again.status_code == 200 and again.json()["receipt_no"] == 1


def test_isolation(users):
    a, b = users
    lid = publish(a)
    d = a.post("/api/listings", LISTING).json()
    assert b.post(f"/api/listings/{d['id']}/publish-proposal").status_code in (404,)
    assert b.post(f"/api/listings/{lid}/close").status_code == 404
    assert b.get("/api/trades/not-a-real-id").status_code == 404


def test_stale_card_after_draft_edit_is_rejected(users):
    a, _ = users
    d = a.post("/api/listings", LISTING).json()
    card = a.post(f"/api/listings/{d['id']}/publish-proposal").json()["card"]
    a.post("/api/listings", {**LISTING, "listing_id": d["id"], "ask_price": {"value": 2, "per": "kg"}})  # price edited after the card was shown
    r = a.approve(card, acknowledge_price_warning=True)
    assert r.status_code == 409 and r.json()["error"]["code"] == "TERMS_CHANGED"
    assert a.get("/api/listings/mine").json()["listings"][0]["status"] == "DRAFT"  # nothing was published


def test_wrong_args_hash_and_double_tap(users):
    a, _ = users
    d = a.post("/api/listings", LISTING).json()
    card = a.post(f"/api/listings/{d['id']}/publish-proposal").json()["card"]
    bad = a.post(f"/api/approvals/{card['data']['pending_id']}/decision", {"decision": "approve", "args_hash": "0" * 64})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "TERMS_CHANGED"
    ok1, ok2 = a.approve(card, acknowledge_price_warning=True), a.approve(card, acknowledge_price_warning=True)
    assert ok1.status_code == ok2.status_code == 200
    assert ok1.json()["status"] == ok2.json()["status"] == "EXECUTED" and ok1.json()["result"]["id"] == ok2.json()["result"]["id"]
    assert len([x for x in a.get("/api/listings/mine").json()["listings"] if x["status"] == "PUBLISHED"]) == 1


def test_price_warning_needs_acknowledgement(users):
    a, _ = users
    a.get("/api/market/prices", params={"commodity": "Tomato", "q": "Hyderabad"})  # stores real-shaped observations in the cache
    d = a.post("/api/listings", {**LISTING, "ask_price": {"value": 900, "per": "kg"}}).json()
    assert d["price_warning"]["code"] == "out_of_band" and d["reference_paise_per_kg"]
    card = a.post(f"/api/listings/{d['id']}/publish-proposal").json()["card"]
    assert card["data"]["warning"]["code"] == "out_of_band"
    r = a.approve(card)  # without the second confirm control
    assert r.status_code == 400 and r.json()["error"]["code"] == "PRECONDITION_FAILED"
    assert a.get("/api/listings/mine").json()["listings"][0]["status"] == "DRAFT"
    card2 = a.post(f"/api/listings/{d['id']}/publish-proposal").json()["card"]
    assert a.approve(card2, acknowledge_price_warning=True).status_code == 200


def test_counter_after_prepare_cancels_pending_trade(users):
    a, b = users
    lid = publish(a)
    v1 = offer_flow(a, b, lid, 20)
    t = a.approve(a.post(f"/api/offers/{v1}/accept").json()["card"]).json()["result"]  # seller accepts the buyer's offer
    assert t["status"] == "PENDING"
    c = a.post(f"/api/offers/{v1}/counter", {"price": {"value": 21, "per": "kg"}})
    assert c.status_code == 200, c.text
    assert a.approve(c.json()["card"]).status_code == 200
    assert a.get(f"/api/trades/{t['id']}").json()["status"] == "CANCELLED"
    assert a.get(f"/api/trades/{t['id']}").json()["cancel_reason"] == "TERMS_CHANGED"
    stale = b.post(f"/api/trades/{t['id']}/approve", {"terms_hash": t["terms_hash"]})  # the earlier approval can never commit anything
    assert stale.status_code == 409
    assert a.get("/api/listings/mine").json()["listings"][0]["quantity_available_g"] == 500_000

def test_stale_contact_consent_rejected(users):
    a, b = users
    b.patch("/api/me", {"contact_phone": "9123456789"})
    lid = publish(a)
    v1 = offer_flow(a, b, lid, 20)
    acc = a.post(f"/api/offers/{v1}/accept").json()["card"]
    a.patch("/api/me", {"contact_phone": "9000000001"})
    a_hash = hashlib.sha256(b"+919000000001").hexdigest()
    stale_hash = hashlib.sha256(b"+910000000000").hexdigest()
    r = a.approve(acc, share_contact=True, shown_phone_hash=stale_hash)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONTACT_CHANGED"
    ok = a.approve(a.post(f"/api/offers/{v1}/accept").json()["card"], share_contact=True, shown_phone_hash=a_hash)
    assert ok.status_code == 200


def test_cannot_trade_with_self_or_over_quantity(users):
    a, b = users
    lid = publish(a)
    assert a.post("/api/offers/draft", {"listing_id": lid, "price": {"value": 20, "per": "kg"}}).status_code == 409  # self trade
    r = b.post("/api/offers/draft", {"listing_id": lid, "quantity": {"value": 900, "unit": "kg"}})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVENTORY_UNAVAILABLE"


def test_visitor_cannot_use_marketplace(client):
    assert client.get("/api/listings/mine").status_code == 401
    assert client.post("/api/listings", json=LISTING).status_code in (401, 403)
    assert client.get("/api/history").status_code == 401
    assert client.get("/api/market/prices", params={"commodity": "Tomato", "q": "Hyderabad"}).status_code == 200  # market is public
