"""Synthetic principals and records, real PostgreSQL 16 and HTTP. No live calls."""

import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from bootstrap.app import app
from adapters.access import engine, Sql
from adapters import farmer_http
from market.reference import reference


@pytest.fixture()
def actors(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    clients = []
    for role in ("SELLER", "BUYER", "SELLER"):
        peer = f"127.{1 + secrets.randbelow(250)}.{secrets.randbelow(255)}.{1 + secrets.randbelow(254)}"
        c = TestClient(app, base_url="http://127.0.0.1", client=(peer, 50000), headers={"Origin": "http://127.0.0.1"})
        user = call(
            c,
            "/auth/register",
            {
                "username": "s2_" + uuid4().hex,
                "password": secrets.token_urlsafe(20),
                "role": role,
                "language": "en",
                "display_name": "Synthetic S2",
                "declared_locality": {
                    "pin": "999999",
                    "office_name": "Fictional S2",
                    "district": "Synthetic district",
                    "state": "Synthetic",
                    "confirmed": True,
                },
            },
        )
        c.headers["X-CSRF-Token"] = user["csrf"]
        clients.append(c)
    yield clients
    for client in clients:
        client.close()


def call(c, path, body=None, status=200, method=None):
    response = c.request(
        method or ("POST" if body is not None else "GET"),
        "/api/v1" + path,
        json=body,
        headers={"Idempotency-Key": uuid4().hex},
    )
    assert response.status_code == status, (path, response.status_code, response.text[:250])
    return response.json()


def decide(c, v, result="APPROVE", http=200):
    return call(c, f"/proposals/{v['id']}/decision", {"decision": result, "expected_hash": v["hash"]}, http)[
        "recorded_action_outcome"
    ]


def test_listing_state_and_impact(actors):
    seller, buyer, stranger = actors
    now = datetime.now(timezone.utc)
    crop = call(seller, "/commodities?query=టమాటా")["items"][0]
    uid = call(seller, "/me")
    fields = {
        "commodity_id": crop["id"],
        "locality_id": uid["locality_id"],
        "pickup_mode": "BUYER_PICKUP",
        "ready_on": (now + timedelta(days=1)).date().isoformat(),
        "available_until": (now + timedelta(days=4)).isoformat(),
        "qty_kg": 177,
        "ask_rate_paise_per_kg": 2781,
        "divisible": True,
    }
    call(buyer, "/seller/drafts", fields, 403)
    d = call(seller, "/seller/drafts", fields)
    assert d["state"] == "DRAFT" and d["locality_state"] == "Synthetic"
    path = "/seller/drafts/" + d["id"]
    call(stranger, path + "/publication-review", {"expected_revision": 1}, 404)
    review = call(seller, path + "/publication-review", {"expected_revision": 1})
    assert review["canonical_display"]["gross_paise"] == 177 * 2781
    assert decide(seller, review, "REJECT")["status"] == "REJECTED"
    pending = call(seller, path + "/publication-review", {"expected_revision": 1})
    assert call(seller, path, {"expected_revision": 1, "qty_kg": 111}, method="PATCH")["version"] == 2
    call(seller, path, {"expected_revision": 1, "qty_kg": 200}, 409, "PATCH")
    assert decide(seller, pending, http=409)["status"] == "STALE"
    assert call(seller, "/seller/listings")["items"] == []
    review = call(seller, path + "/publication-review", {"expected_revision": 2})
    listing = decide(seller, review)["listing_id"]
    assert decide(seller, review)["listing_id"] == listing
    base = "/listings/" + listing
    assert call(seller, "/seller/drafts")["items"] == []
    call(stranger, base + "/close-review", {"expected_revision": 1}, 404)
    closing = call(seller, base + "/close-review", {"expected_revision": 1})
    call(
        seller,
        base + "/renew-review",
        {"expected_revision": 1, "available_until": fields["available_until"]},
        422,
    )
    renewal = call(
        seller,
        base + "/renew-review",
        {"expected_revision": 1, "available_until": (now + timedelta(days=6)).isoformat()},
    )
    assert decide(seller, renewal)["status"] == "RENEWED"
    assert call(seller, f"/proposals/{closing['id']}")["state"] == "STALE"
    current = call(seller, "/seller/listings")["items"][0]
    assert (
        current["remaining_qty_kg"] == 111
        and current["ask_rate_paise_per_kg"] == 2781
        and current["version"] == 2
    )
    closing = call(seller, base + "/close-review", {"expected_revision": 2})
    proposed = call(
        buyer,
        "/offers/standalone-review",
        {
            "listing_id": listing,
            "independent": True,
            "qty_kg": 20,
            "rate_paise_per_kg": 2220,
            "pickup": fields["ready_on"],
        },
    )
    offer = decide(buyer, proposed)["offer_id"]
    assert decide(seller, closing, http=409)["status"] == "STALE"
    review = call(
        seller, base + "/replace-review", {"expected_revision": 2, "replacement": {**fields, "qty_kg": 95}}
    )
    assert review["canonical_display"]["cancelled_open_offers"] == 1
    replacement = decide(seller, review)["listing_id"]
    assert replacement != listing and call(buyer, "/offers/" + offer)["state"] == "CANCELLED"
    public = call(buyer, "/marketplace/listings?seller_id=" + uid["id"])["items"]
    assert len(public) == 1 and public[0]["remaining_qty_kg"] == 95
    assert (
        decide(seller, call(seller, "/listings/" + replacement + "/close-review", {"expected_revision": 1}))[
            "status"
        ]
        == "CLOSED"
    )
    assert not call(buyer, "/marketplace/listings?seller_id=" + uid["id"])["items"]


def test_agmarknet_snapshot_and_offline_fallback(actors, monkeypatch):
    seller = actors[0]
    me = call(seller, "/me")
    crop = call(seller, "/commodities?query=tomato")["items"][0]
    url = f"/market/references?locality_id={me['locality_id']}&commodity_id={crop['id']}"
    monkeypatch.setenv("MARKET_LIVE", "1")
    monkeypatch.setattr(farmer_http, "_attempts", {})

    async def unavailable(self, commodity, state):
        raise TimeoutError

    monkeypatch.setattr(farmer_http.AgmarknetOfficial, "fetch", unavailable)
    assert call(seller, url)["refresh"] == "UNAVAILABLE"
    assert call(seller, url)["refresh"] == "RETRY_LATER"
    with engine.connect() as conn:
        u = Sql(conn)
        # Test-only geography rolled back on connection close. No invented price observations.
        area = u.one(
            """INSERT INTO localities(pin,office_name,district,state,source_version,source_ref)
                      VALUES ('999999','Synthetic fixture','Hyderabad','Telangana','test',:code) RETURNING id""",
            code=uuid4().hex,
        )
        refs = reference(u, crop["id"], area["id"], history_days=36500)
        assert refs["geographic_scope"] == "DISTRICT"
        assert all(
            r["district"] == "Hyderabad" and r["source"].startswith("Agmarknet") for r in refs["prices"]
        )
        assert all(
            r["retrieved_at"] and r["observed_on"] and r["original_unit"] == "INR/quintal"
            for r in refs["prices"]
        )
