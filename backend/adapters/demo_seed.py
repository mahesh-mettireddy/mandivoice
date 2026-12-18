"""Optional idempotent local-only demo fixture seed for self-hosted showcase runs.

Creates three clearly labeled synthetic accounts (no real personal data) and two published
Tomato listings (300 kg @ ₹24/kg + 200 kg @ ₹26/kg = 500 kg) plus one active 500 kg
Tomato buyer goal capped at ₹13,000 (allocates ₹12,400 with ₹600 unused budget).

Strictly refused outside APP_ENV=local or whenever K_SERVICE / PUBLIC_BASE_URL is set.
"""

from __future__ import annotations

import os
from datetime import datetime, time, timedelta
from uuid import UUID, uuid4

from adapters.access import Sql, engine
from adapters.identity_store import ArgonPasswords, Directory, Sessions, Users
from authorization.review import decide
from commerce import procurement, supply
from identity.contracts import Credentials, Registration
from identity.service import Identity
from market.reference import INDIA
from shared.core import Principal, Uow

DEMO_PASSWORD = os.getenv("SEED_DEMO_PASSWORD", "").strip()
DEMO_LOCALITY = {
    "pin": "500001",
    "office_name": "Hyderabad GPO",
    "district": "Hyderabad",
    "state": "Telangana",
    "confirmed": True,
}
ACCOUNTS = (
    ("demo_farmer_1", "SELLER", "en", "Demo Farmer Ravi"),
    ("demo_farmer_2", "SELLER", "en", "Demo Farmer Lakshmi"),
    ("demo_buyer_1", "BUYER", "en", "Demo Buyer Ananya"),
)


def _allowed() -> bool:
    flag = os.getenv("SEED_DEMO_DATA", "false").strip().lower() in {"1", "true", "yes", "on"}
    if not (
        flag
        and os.getenv("APP_ENV") == "local"
        and not os.getenv("K_SERVICE")
        and not os.getenv("PUBLIC_BASE_URL")
    ):
        return False
    if len(DEMO_PASSWORD) < 12:
        print("Demo seed skipped: set SEED_DEMO_PASSWORD (min 12 chars) in your local .env.")
        return False
    return True


def _ensure_user(u: Uow, username: str, role: str, language: str, display_name: str) -> Principal:
    row = u.one("SELECT id, role FROM users WHERE username=:name", name=username)
    if row:
        sess = u.one("SELECT id FROM sessions WHERE user_id=:uid ORDER BY created_at DESC LIMIT 1", uid=row["id"])
        if sess:
            return Principal(user_id=UUID(str(row["id"])), role=str(row["role"]), session_id=UUID(str(sess["id"])))
        # Ensure a synthetic session exists only for idempotent seeding ownership checks.
        me, _ = Identity(Users(u), Sessions(u), Directory(u), ArgonPasswords(), 3600).login(
            Credentials.model_validate({"username": username, "password": DEMO_PASSWORD}), None
        )
        sess2 = u.one("SELECT id FROM sessions WHERE user_id=:uid ORDER BY created_at DESC LIMIT 1", uid=me.user_id)
        if not sess2:
            raise RuntimeError("Failed to establish demo seed session")
        return Principal(user_id=me.user_id, role=str(row["role"]), session_id=UUID(str(sess2["id"])))
    reg = Registration.model_validate(
        {
            "username": username,
            "password": DEMO_PASSWORD,
            "role": role,
            "language": language,
            "display_name": display_name,
            "declared_locality": DEMO_LOCALITY,
        }
    )
    me, _ = Identity(Users(u), Sessions(u), Directory(u), ArgonPasswords(), 3600).register(reg, None)
    sess = u.one("SELECT id FROM sessions WHERE user_id=:uid ORDER BY created_at DESC LIMIT 1", uid=me.user_id)
    if not sess:
        raise RuntimeError("Failed to establish demo seed session")
    return Principal(user_id=me.user_id, role=role, session_id=UUID(str(sess["id"])))


def _seed_listing(u: Uow, p: Principal, tomato_id: UUID, locality_id: UUID, qty_kg: int, rate_paise: int) -> None:
    existing = supply.listings(u, p, own=True, commodity_id=tomato_id, limit=5)["items"]
    if any(x["status"] == "PUBLISHED" and int(x["remaining_qty_kg"]) > 0 for x in existing):
        return
    today = u.now().astimezone(INDIA).date()
    ready = today + timedelta(days=1)
    until = datetime.combine(today + timedelta(days=30), time.max, INDIA)
    draft = supply.draft(
        u,
        p,
        supply.DraftFields(
            commodity_id=tomato_id,
            locality_id=locality_id,
            qty_kg=qty_kg,
            ask_rate_paise_per_kg=rate_paise,
            ready_on=ready,
            available_until=until,
            pickup_mode="BUYER_PICKUP",
            divisible=True,
        ),
    )
    proposal = supply.publish(u, p, draft["id"], supply.Review(expected_revision=draft["version"]))
    from adapters.farmer_http import handlers as farmer_handlers

    decide(u, p, proposal["id"], uuid4().hex, "APPROVE", proposal["hash"], farmer_handlers)


def _seed_goal(u: Uow, p: Principal, tomato_id: UUID) -> None:
    existing = procurement.goals(u, p, limit=10)["items"]
    if any(g["status"] == "ACTIVE" and str(g.get("commodity_id")) == str(tomato_id) for g in existing):
        return
    needed = u.now().astimezone(INDIA).date() + timedelta(days=7)
    procurement.create(
        u,
        p,
        procurement.GoalPatch(
            expected_revision=1,
            commodity_id=tomato_id,
            qty_kg=500,
            budget_mode="CAPPED",
            budget_paise=1300000,
            locality_scope=procurement.Scope(mode="ANY", locality_ids=[]),
            needed_by=needed,
            pickup_mode="BUYER_PICKUP",
            grade_policy=procurement.Grade(mode="ANY"),
            allow_multiple=True,
            supplier_mode="ANY",
            supplier_ids=[],
            status="ACTIVE",
        ),
    )


def seed_demo() -> int:
    if not _allowed():
        print("Demo seed skipped (SEED_DEMO_DATA disabled or non-local environment).")
        return 0
    with engine.begin() as conn:
        u = Sql(conn)
        crop = u.one("SELECT id FROM commodities WHERE canonical_name='Tomato' AND enabled")
        if not crop:
            print("Demo seed skipped: run adapters.farmer_data first.")
            return 0
        tomato_id = UUID(str(crop["id"]))
        principals: dict[str, Principal] = {}
        for uname, role, lang, label in ACCOUNTS:
            principals[uname] = _ensure_user(u, uname, role, lang, label)
        loc_row = u.one("SELECT locality_id FROM profiles WHERE user_id=:uid", uid=principals["demo_farmer_1"].user_id)
        if not loc_row:
            return 0
        loc_id = UUID(str(loc_row["locality_id"]))
        _seed_listing(u, principals["demo_farmer_1"], tomato_id, loc_id, 300, 2400)
        _seed_listing(u, principals["demo_farmer_2"], tomato_id, loc_id, 200, 2600)
        _seed_goal(u, principals["demo_buyer_1"], tomato_id)
        # Clear temporary seeding sessions so no live cookie stays parked in DB.
        for p in principals.values():
            u.run("DELETE FROM sessions WHERE user_id=:uid", uid=p.user_id)
        print("Demo seed ready: demo_farmer_1, demo_farmer_2, demo_buyer_1 (local-only synthetic accounts).")
        return 3


if __name__ == "__main__":
    seed_demo()
