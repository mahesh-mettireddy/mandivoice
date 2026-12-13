"""M11. Inbound use cases prepare immutable reviews. Only M10 may execute them."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, StrictBool, field_validator

from authorization.review import Handler, HandlerMap, event, prepare
from commerce.collection import compatible, window
from commerce.procurement import eligibility, progress
from commerce.supply import decrement
from shared.core import Body, Fault, Principal, Qty, Rate, Uow, canonical, digest, goods_total, require

Row = dict[str, Any]
Revision = Annotated[int, Field(strict=True, ge=1)]
IST = ZoneInfo("Asia/Kolkata")
CANCEL = {"REJECT_OFFER", "WITHDRAW_OFFER"}


class Terms(Body):
    qty_kg: Qty
    rate_paise_per_kg: Rate
    pickup: date = Field(lt=date.max)

    @field_validator("pickup", mode="before")
    @classmethod
    def calendar_date(cls, value: object) -> object:
        if type(value) is date:
            return value
        if not isinstance(value, str) or len(value) != 10 or value[4] != "-" or value[7] != "-":
            raise ValueError("Use a calendar date")
        return date.fromisoformat(value)


class GoalTerms(Terms):
    listing_id: UUID
    expected_revision: Revision


class GoalOffer(GoalTerms):
    consent_id: UUID | None = None


class Independent(Terms):
    listing_id: UUID
    independent: StrictBool


class Existing(Body):
    expected_version: Revision


class Counter(Existing, Terms):
    pass


def _must(row: Row | None) -> Row:
    if row is None:
        raise Fault("NOT_FOUND", 404)
    return row


def _fresh(value: object) -> None:
    require(value, "STALE", 409)


def _buyer(p: Principal) -> None:
    require(p.role == "BUYER", "FORBIDDEN", 403)


def _listing(u: Uow, listing_id: UUID) -> Row:
    return _must(
        u.one(
            """SELECT l.*,c.canonical_name AS commodity, v.name AS variety,
        s.display_name AS seller, concat_ws(', ',a.office_name,a.district,a.state) AS locality
        FROM listings l JOIN profiles s ON s.user_id=l.seller_id JOIN localities a ON a.id=l.locality_id
        JOIN commodities c ON c.id=l.commodity_id LEFT JOIN varieties v ON v.id=l.variety_id
        WHERE l.id=:lid""",
            lid=listing_id,
        )
    )


def _offer(u: Uow, p: Principal, oid: UUID) -> Row:
    return _must(
        u.one(
            """SELECT o.*,b.display_name AS buyer
        FROM offers o JOIN profiles b ON b.user_id=o.buyer_id
        WHERE o.id=:oid AND ((o.buyer_id=:uid AND :role='BUYER') OR
        (o.seller_id=:uid AND :role='SELLER'))""",
            oid=oid,
            uid=p.user_id,
            role=p.role,
        )
    )


def _goal(u: Uow, gid: UUID, buyer: UUID) -> Row:
    return _must(u.one("SELECT * FROM buyer_goals WHERE id=:gid AND buyer_id=:buyer", gid=gid, buyer=buyer))


def _terms(u: Uow, o: Row) -> Row:
    return _must(
        u.one(
            """SELECT * FROM offer_terms WHERE offer_id=:oid AND terms_version=:v""",
            oid=o["id"],
            v=o["current_terms_version"],
        )
    )


def _public(terms: Row) -> Row:
    return {
        **terms["collection_terms"],
        **{
            k: terms[k]
            for k in (
                "terms_version",
                "qty_kg",
                "rate_paise_per_kg",
                "total_paise",
                "expires_at",
                "terms_hash",
                "proposer_id",
            )
        },
    }


def _remaining(u: Uow, goal: Row) -> Row:
    totals = progress(u, goal)
    amount = totals["remaining_budget_paise"]
    return {
        "goal_revision": goal["revision"],
        "reviewed_remaining_qty": int(totals["remaining_qty_kg"]),
        "reviewed_remaining_budget_mode": goal["budget_mode"],
        "reviewed_remaining_budget_paise": int(amount) if amount is not None else None,
    }


def _validate_goal(u: Uow, goal: Row, listing: Row, terms: Row, *, expose_budget: bool = True) -> Row:
    _fresh(goal["status"] == "ACTIVE" and goal["budget_mode"] != "UNKNOWN")
    snapshot = _remaining(u, goal)
    _fresh(eligibility(u, goal, listing)[0] == "COMPATIBLE")
    _fresh(date.fromisoformat(terms["pickup"]) <= goal["needed_by"])
    _fresh(goal["pickup_mode"] in ("BOTH", terms["pickup_mode"]))
    _fresh(snapshot["reviewed_remaining_qty"] >= terms["qty_kg"])
    if not goal["allow_multiple"]:
        _fresh(
            not u.one(
                "SELECT 1 FROM agreements WHERE goal_id=:g AND listing_id<>:l LIMIT 1",
                g=goal["id"],
                l=listing["id"],
            )
        )
    if goal["budget_mode"] == "CAPPED" and terms["total_paise"] > snapshot["reviewed_remaining_budget_paise"]:
        if expose_budget:
            raise Fault(
                "BUDGET_EXCEEDED",
                409,
                {"remaining_budget_paise": int(snapshot["reviewed_remaining_budget_paise"])},
            )
        raise Fault("STALE", 409)
    return snapshot


def _validate_listing(listing: Row, terms: Row, now: datetime) -> None:
    pickup = date.fromisoformat(terms["pickup"])
    if listing["status"] == "SOLD_OUT":
        raise Fault("INSUFFICIENT_STOCK", 409, {"available_qty_kg": 0})
    _fresh(listing["status"] == "PUBLISHED" and listing["available_until"] > now)
    require(
        terms["qty_kg"] <= listing["remaining_qty_kg"],
        "INSUFFICIENT_STOCK",
        409,
        {"available_qty_kg": int(listing["remaining_qty_kg"])},
    )
    _fresh(listing["divisible"])
    _fresh(terms["pickup_mode"] in ("BUYER_PICKUP", "SELLER_DELIVERY"))
    _fresh(compatible(listing["pickup_mode"], terms["pickup_mode"]))
    dates = window(listing["ready_on"], listing["available_until"], now)
    _fresh(dates is not None and dates[0] <= pickup <= dates[1])
    _fresh(datetime.fromisoformat(str(terms["expires_at"])) > now)


def _shared(listing: Row, buyer_id: UUID, buyer: str) -> Row:
    return dict(
        listing_id=listing["id"],
        buyer_id=buyer_id,
        buyer=buyer,
        **{
            k: listing[k]
            for k in ("seller_id", "seller", "commodity", "variety", "declared_grade", "locality")
        },
    )


def _scope(listing: Row, terms: Row) -> str:
    return digest(
        {
            "version": listing["version"],
            "pickup": terms["pickup"],
            "pickup_mode": terms["pickup_mode"],
            "locality_id": listing["locality_id"],
        }
    )


def _bound(u: Uow, o: Row) -> Row | None:
    return u.one(
        """SELECT * FROM partial_consents WHERE bound_offer_id=:o
           AND bound_terms_version=:v AND state='VALID'""",
        o=o["id"],
        v=o["current_terms_version"],
    )


def _matches(c: Row | None, goal: Row, snapshot: Row, listing: Row, terms: Row, now: datetime) -> bool:
    if c is None:
        return False
    return bool(
        c["state"] == "VALID"
        and c["expires_at"] > now
        and c["buyer_id"] == goal["buyer_id"]
        and c["goal_id"] == goal["id"]
        and c["goal_revision"] == snapshot["goal_revision"]
        and c["listing_id"] == listing["id"]
        and c["qty_kg"] == terms["qty_kg"]
        and c["max_rate_paise_per_kg"] >= terms["rate_paise_per_kg"]
        and c["pickup_scope_hash"] == _scope(listing, terms)
        and c["reviewed_remaining_qty"] == snapshot["reviewed_remaining_qty"]
        and c["reviewed_budget_mode"] == snapshot["reviewed_remaining_budget_mode"]
        and c["reviewed_remaining_budget"] == snapshot["reviewed_remaining_budget_paise"]
    )


def _check(u: Uow, p: Principal, q: Row) -> None:
    """Re-evaluate against authoritative state. Seller-only actions never probe private limits."""
    action = q["action_kind"]
    data, versions = q["canonical_payload"], q["expected_versions"]
    listing = _listing(u, q["listing_id"])
    _fresh(p.user_id == q["actor_id"] and listing["version"] == versions["listing"])
    o = _offer(u, p, q["offer_id"]) if q["offer_id"] else None
    terms = None
    if o:
        _fresh(o["listing_id"] == listing["id"] and o["seller_id"] == listing["seller_id"])
        _fresh(o["goal_id"] == q["goal_id"] and o["state"] == "OPEN" and o["version"] == versions["offer"])
        terms = _terms(u, o)
        _fresh(terms["expires_at"] > u.now() and terms["terms_version"] == versions["terms"])
        if action in CANCEL:
            _fresh((action == "WITHDRAW_OFFER") == (terms["proposer_id"] == p.user_id))
            return
        if action != "COUNTER_OFFER":
            _fresh(terms["terms_hash"] == data["terms_hash"])
            _fresh(all(canonical(data[k]) == canonical(v) for k, v in _public(terms).items()))
    else:
        _buyer(p)
        _fresh(p.user_id != listing["seller_id"])
    _validate_listing(listing, data, u.now())
    if action == "PARTIAL_CONSENT":
        _buyer(p)
        _fresh(q["goal_id"])
    if not q["goal_id"]:
        if not o:
            _fresh(data.get("independent") is True)
        return
    if p.role == "SELLER" and (action != "APPROVE_OFFER" or not o or not _approved(u, o, o["buyer_id"])):
        return
    goal = _goal(u, q["goal_id"], o["buyer_id"] if o else p.user_id)
    snapshot = _validate_goal(u, goal, listing, data, expose_budget=(p.role == "BUYER"))
    if p.role == "BUYER":
        _fresh(all(snapshot[k] == versions[k] for k in snapshot))
    if terms and action != "COUNTER_OFFER":
        _fresh(all(snapshot[k] == terms[k] for k in snapshot))
    partial = data["qty_kg"] < snapshot["reviewed_remaining_qty"]
    if action == "PARTIAL_CONSENT":
        _fresh(partial)
    elif action == "SUBMIT_OFFER":
        if partial:
            require(data.get("consent_id"), "CONSENT_REQUIRED", 409)
            c = u.one(
                """SELECT * FROM partial_consents WHERE id=:id AND buyer_id=:buyer
                         AND bound_offer_id IS NULL""",
                id=UUID(data["consent_id"]),
                buyer=p.user_id,
            )
            _fresh(_matches(c, goal, snapshot, listing, data, u.now()))
        else:
            _fresh(not data.get("consent_id"))
    elif partial and action == "APPROVE_OFFER" and o:
        _fresh(_matches(_bound(u, o), goal, snapshot, listing, data, u.now()))


def _propose(
    u: Uow,
    p: Principal,
    action: str,
    listing: Row,
    body: Terms | None,
    o: Row | None = None,
    goal: Row | None = None,
    resolve_consent: bool = False,
) -> Row:
    data: Row
    oid = o["id"] if o else None
    gid = o["goal_id"] if o else (goal["id"] if goal else None)
    versions = {"listing": listing["version"]}
    if o:
        buyer_id, buyer = o["buyer_id"], o["buyer"]
        current = _terms(u, o)
        versions.update(offer=o["version"], terms=o["current_terms_version"])
    else:
        buyer_id = p.user_id
        buyer = _must(u.one("SELECT display_name FROM profiles WHERE user_id=:id", id=buyer_id))[
            "display_name"
        ]
    data = _shared(listing, buyer_id, buyer)
    if body:
        pickup_end = datetime.combine(body.pickup + timedelta(days=1), time.min, IST).astimezone(UTC)
        mode = listing["pickup_mode"]
        if mode == "BOTH":
            mode = (
                current["collection_terms"]["pickup_mode"]
                if o
                else "SELLER_DELIVERY"
                if goal and goal["pickup_mode"] == "SELLER_DELIVERY"
                else "BUYER_PICKUP"
            )
        data.update(
            qty_kg=body.qty_kg,
            rate_paise_per_kg=body.rate_paise_per_kg,
            total_paise=goods_total(body.qty_kg, body.rate_paise_per_kg),
            pickup=body.pickup.isoformat(),
            pickup_mode=mode,
            expires_at=min(pickup_end, listing["available_until"]),
            terms_version=o["current_terms_version"] + 1 if o else 1,
            proposer_id=p.user_id,
        )
        if o:
            data["previous_terms"] = _public(current)
        if isinstance(body, GoalOffer) and body.consent_id:
            data["consent_id"] = str(body.consent_id)
        if isinstance(body, Independent):
            data["independent"] = body.independent
    else:
        data.update(_public(current))
    if p.role == "BUYER" and gid and action not in CANCEL:
        goal = goal or _goal(u, gid, p.user_id)
        _fresh(goal["status"] == "ACTIVE")
        versions.update(_remaining(u, goal))
        data["remaining_if_others_fail_kg"] = versions["reviewed_remaining_qty"] - data["qty_kg"]
        if resolve_consent and action == "SUBMIT_OFFER" and data["remaining_if_others_fail_kg"] > 0:
            # Only a standalone, unbound grant for this exact reviewed context can
            # be attached. _check revalidates at preparation and under execution locks.
            candidates = u.all(
                """SELECT id FROM partial_consents WHERE buyer_id=:buyer AND goal_id=:goal
                   AND goal_revision=:revision AND listing_id=:listing AND qty_kg=:qty
                   AND reviewed_remaining_qty=:remaining AND reviewed_budget_mode=:mode
                   AND reviewed_remaining_budget IS NOT DISTINCT FROM :budget
                   AND max_rate_paise_per_kg>=:rate AND pickup_scope_hash=:scope
                   AND state='VALID' AND bound_offer_id IS NULL AND expires_at>clock_timestamp()
                   LIMIT 2""",
                buyer=p.user_id, goal=gid, revision=versions["goal_revision"], listing=listing["id"],
                qty=data["qty_kg"], remaining=versions["reviewed_remaining_qty"],
                mode=versions["reviewed_remaining_budget_mode"], budget=versions["reviewed_remaining_budget_paise"],
                rate=data["rate_paise_per_kg"], scope=_scope(listing, data),
            )
            require(len(candidates) == 1, "CONSENT_REQUIRED", 409)
            data["consent_id"] = str(candidates[0]["id"])
    _check(
        u,
        p,
        {
            "action_kind": action,
            "canonical_payload": data,
            "expected_versions": versions,
            "actor_id": p.user_id,
            "listing_id": listing["id"],
            "offer_id": oid,
            "goal_id": gid,
        },
    )
    return prepare(
        u,
        p,
        action,
        "OFFER" if o else "LISTING",
        oid or listing["id"],
        data,
        versions,
        listing_id=listing["id"],
        goal_id=gid,
        offer_id=oid,
        expires_at=data["expires_at"],
    )


def request_consent(u: Uow, p: Principal, goal_id: UUID, body: GoalTerms) -> Row:
    _buyer(p)
    goal = _goal(u, goal_id, p.user_id)
    _fresh(goal["revision"] == body.expected_revision)
    return _propose(u, p, "PARTIAL_CONSENT", _listing(u, body.listing_id), body, goal=goal)


def linked(u: Uow, p: Principal, goal_id: UUID, body: GoalOffer, *, selected_version: int | None = None) -> Row:
    _buyer(p)
    goal = _goal(u, goal_id, p.user_id)
    _fresh(goal["revision"] == body.expected_revision)
    listing = _listing(u, body.listing_id)
    if selected_version is not None:
        _fresh(listing["version"] == selected_version and body.consent_id is None)
    return _propose(u, p, "SUBMIT_OFFER", listing, body, goal=goal, resolve_consent=selected_version is not None)


def standalone(u: Uow, p: Principal, body: Independent) -> Row:
    _buyer(p)
    require(body.independent, "CONFIRM_INDEPENDENT")
    return _propose(u, p, "SUBMIT_OFFER", _listing(u, body.listing_id), body)


def counter(u: Uow, p: Principal, offer_id: UUID, body: Counter) -> Row:
    o = _offer(u, p, offer_id)
    _fresh(o["version"] == body.expected_version)
    return _propose(u, p, "COUNTER_OFFER", _listing(u, o["listing_id"]), body, o)


def review(u: Uow, p: Principal, offer_id: UUID, body: Existing, action: str) -> Row:
    require(action in CANCEL | {"APPROVE_OFFER", "PARTIAL_CONSENT"}, "INVALID_ACTION")
    o = _offer(u, p, offer_id)
    _fresh(o["version"] == body.expected_version)
    return _propose(u, p, action, _listing(u, o["listing_id"]), None, o)


# M10 visits these parents before it locks the proposal. No joins in locking queries.
def lock(u: Uow, p: Principal, q: Row) -> None:
    if q["goal_id"] and q["action_kind"] not in CANCEL:
        _must(u.one("SELECT id FROM buyer_goals WHERE id=:id FOR NO KEY UPDATE", id=q["goal_id"]))
    _must(u.one("SELECT id FROM listings WHERE id=:id FOR NO KEY UPDATE", id=q["listing_id"]))
    if q["offer_id"]:
        _must(u.one("SELECT id FROM offers WHERE id=:id FOR NO KEY UPDATE", id=q["offer_id"]))


def valid(u: Uow, p: Principal, q: Row) -> bool:
    try:
        _check(u, p, q)
        return True
    except Fault:
        return False


def _approved(u: Uow, o: Row, actor: UUID) -> bool:
    return bool(
        u.one(
            """SELECT 1 FROM offer_approvals WHERE offer_id=:id AND terms_version=:v
                      AND actor_id=:actor""",
            id=o["id"],
            v=o["current_terms_version"],
            actor=actor,
        )
    )


def _notify(u: Uow, p: Principal, q: Row, o: Row, kind: str, agreement_id: UUID | None = None) -> Row:
    outcome: Row = {"status": kind, "offer_id": o["id"]}
    if agreement_id:
        outcome["agreement_id"] = agreement_id
    for uid in (o["seller_id"], o["buyer_id"]):
        event(u, p.user_id, uid, kind, "OFFER", o["id"], outcome, f"{q['id']}:{uid}")
    return outcome


def _consent(u: Uow, p: Principal, q: Row, listing: Row, o: Row | None) -> Row:
    versions, data = q["expected_versions"], q["canonical_payload"]
    version = o["current_terms_version"] if o else None
    if o:
        u.run(
            """UPDATE partial_consents SET state='INVALIDATED' WHERE bound_offer_id=:oid
                 AND bound_terms_version=:v AND state='VALID'""",
            oid=o["id"],
            v=version,
        )
    granted = _must(
        u.one(
            """INSERT INTO partial_consents
        (buyer_id,goal_id,goal_revision,listing_id,qty_kg,reviewed_remaining_qty,
        reviewed_budget_mode,reviewed_remaining_budget,max_rate_paise_per_kg,pickup_scope_hash,
        expires_at,source_proposal_id,state,bound_offer_id,bound_terms_version)
        VALUES(:buyer,:goal,:revision,:listing,:qty,:remaining,:mode,:budget,:rate,:scope,
        :expires,:source,'VALID',:oid,:v) RETURNING id""",
            buyer=p.user_id,
            goal=q["goal_id"],
            revision=versions["goal_revision"],
            listing=listing["id"],
            qty=data["qty_kg"],
            remaining=versions["reviewed_remaining_qty"],
            mode=versions["reviewed_remaining_budget_mode"],
            budget=versions["reviewed_remaining_budget_paise"],
            rate=data["rate_paise_per_kg"],
            scope=_scope(listing, data),
            expires=datetime.fromisoformat(data["expires_at"]),
            source=q["id"],
            oid=q["offer_id"],
            v=version,
        )
    )
    result = {"status": "CONSENT_GRANTED", "consent_id": granted["id"]}
    if o:
        result["offer_id"] = o["id"]
    event(u, p.user_id, p.user_id, "CONSENT_GRANTED", "CONSENT", granted["id"], {}, str(q["id"]))
    return result


def _append_terms(u: Uow, p: Principal, q: Row, o: Row) -> None:
    data = q["canonical_payload"]
    scope = {
        k: data[k] for k in ("pickup", "pickup_mode", "locality", "commodity", "variety", "declared_grade")
    }
    shared = {
        "offer_id": o["id"],
        "buyer_id": o["buyer_id"],
        "seller_id": o["seller_id"],
        "listing_id": o["listing_id"],
        "terms_version": data["terms_version"],
        "qty_kg": data["qty_kg"],
        "rate_paise_per_kg": data["rate_paise_per_kg"],
        "total_paise": data["total_paise"],
        "collection_terms": scope,
        "proposer_id": p.user_id,
        "expires_at": data["expires_at"],
    }
    private: Row = {}
    if o["goal_id"]:
        goal = _goal(u, o["goal_id"], o["buyer_id"])
        # A seller's counter may exceed a buyer's cap. Save a private snapshot without
        # exposing its contents or checking private feasibility on that seller response.
        if goal["status"] == "ACTIVE":
            private = _remaining(u, goal)
        else:
            private = {"goal_revision": goal["revision"]}
    u.run(
        """INSERT INTO offer_terms (offer_id,terms_version,qty_kg,rate_paise_per_kg,total_paise,
       collection_terms,expires_at,goal_revision,reviewed_remaining_qty,reviewed_remaining_budget_mode,
       reviewed_remaining_budget_paise,proposer_id,terms_hash)
       VALUES (:oid,:v,:qty,:rate,:total,CAST(:scope AS jsonb),:expires,:revision,:remaining,:mode,:budget,:actor,:hash)""",
        oid=o["id"],
        v=data["terms_version"],
        qty=data["qty_kg"],
        rate=data["rate_paise_per_kg"],
        total=data["total_paise"],
        scope=canonical(scope),
        expires=datetime.fromisoformat(data["expires_at"]),
        revision=private.get("goal_revision"),
        remaining=private.get("reviewed_remaining_qty"),
        mode=private.get("reviewed_remaining_budget_mode"),
        budget=private.get("reviewed_remaining_budget_paise"),
        actor=p.user_id,
        hash=digest(shared),
    )


def _submit(u: Uow, p: Principal, q: Row, listing: Row) -> Row:
    o = _must(
        u.one(
            """INSERT INTO offers (buyer_id,seller_id,listing_id,goal_id,current_terms_version,state,version)
       VALUES(:buyer,:seller,:listing,:goal,1,'OPEN',1) RETURNING *""",
            buyer=p.user_id,
            seller=listing["seller_id"],
            listing=listing["id"],
            goal=q["goal_id"],
        )
    )
    _append_terms(u, p, q, o)
    consent = q["canonical_payload"].get("consent_id")
    if consent:
        _fresh(
            u.run(
                """UPDATE partial_consents SET bound_offer_id=:oid,bound_terms_version=1
               WHERE id=:cid AND bound_offer_id IS NULL AND state='VALID' AND expires_at>clock_timestamp()""",
                oid=o["id"],
                cid=UUID(consent),
            )
            == 1
        )
    return _notify(u, p, q, o, "SUBMITTED")


def _approve(u: Uow, p: Principal, q: Row, o: Row, listing: Row) -> Row:
    if _approved(u, o, p.user_id):
        return {"status": "PENDING_OTHER_PARTY", "offer_id": o["id"]}
    other = o["seller_id"] if p.role == "BUYER" else o["buyer_id"]
    final = _approved(u, o, other)
    terms = _terms(u, o)
    u.run(
        """INSERT INTO offer_approvals (offer_id,terms_version,actor_id,approved_at,approval_proposal_id)
           VALUES(:oid,:v,:actor,clock_timestamp(),:proposal)""",
        oid=o["id"],
        v=o["current_terms_version"],
        actor=p.user_id,
        proposal=q["id"],
    )
    if not final:
        return _notify(u, p, q, o, "PENDING_OTHER_PARTY")
    # Recheck after the approval insert/FK locks. Raising Fault rolls back the whole
    # effect (including this approval) to the M10 savepoint.
    _check(u, p, q)
    _fresh(q["expires_at"] > u.now())
    decrement(u, listing, terms["qty_kg"])
    stamp = {**_shared(listing, o["buyer_id"], o["buyer"]), "terms": _public(terms)}
    agreement = _must(
        u.one(
            """INSERT INTO agreements
         (offer_id,terms_version,buyer_id,seller_id,listing_id,goal_id,commodity_id,
          qty_kg,rate_paise_per_kg,total_paise,agreed_terms,terms_hash,committed_at)
         VALUES(:oid,:v,:buyer,:seller,:listing,:goal,:commodity,:qty,:rate,:total,
                CAST(:stamp AS jsonb),:hash,clock_timestamp()) RETURNING id""",
            oid=o["id"],
            v=terms["terms_version"],
            buyer=o["buyer_id"],
            seller=o["seller_id"],
            listing=o["listing_id"],
            goal=o["goal_id"],
            commodity=listing["commodity_id"],
            qty=terms["qty_kg"],
            rate=terms["rate_paise_per_kg"],
            total=terms["total_paise"],
            stamp=canonical(stamp),
            hash=terms["terms_hash"],
        )
    )
    _fresh(
        u.run(
            """UPDATE offers SET state='COMMITTED',version=version+1
                  WHERE id=:oid AND state='OPEN' AND current_terms_version=:v""",
            oid=o["id"],
            v=terms["terms_version"],
        )
        == 1
    )
    if terms["qty_kg"] == listing["remaining_qty_kg"]:
        cancelled = u.all(
            """UPDATE offers SET state='CANCELLED',version=version+1
               WHERE id IN (
                   SELECT id FROM offers WHERE listing_id=:lid AND id<>:oid AND state='OPEN'
                   ORDER BY id FOR NO KEY UPDATE
               )
               RETURNING id,buyer_id,seller_id""",
            lid=o["listing_id"],
            oid=o["id"],
        )
        for other_offer in cancelled:
            for uid in (other_offer["seller_id"], other_offer["buyer_id"]):
                event(
                    u,
                    p.user_id,
                    uid,
                    "OFFER_CANCELLED",
                    "OFFER",
                    other_offer["id"],
                    {"status": "CANCELLED", "reason": "SOLD_OUT"},
                    f"listing-sold-out:{other_offer['id']}:{uid}",
                )
    return _notify(u, p, q, o, "COMMITTED", agreement["id"])


def execute(u: Uow, p: Principal, q: Row) -> Row:
    action = q["action_kind"]
    listing = _listing(u, q["listing_id"])
    o = _offer(u, p, q["offer_id"]) if q["offer_id"] else None
    if o and action not in CANCEL:
        u.all(
            """SELECT id FROM partial_consents WHERE bound_offer_id=:oid AND bound_terms_version=:v
              AND state='VALID' ORDER BY id FOR NO KEY UPDATE""",
            oid=o["id"],
            v=o["current_terms_version"],
        )
        if action == "APPROVE_OFFER":
            u.all(
                """SELECT actor_id FROM offer_approvals WHERE offer_id=:oid AND terms_version=:v
                  ORDER BY actor_id FOR NO KEY UPDATE""",
                oid=o["id"],
                v=o["current_terms_version"],
            )
    elif q["canonical_payload"].get("consent_id"):
        _must(
            u.one(
                "SELECT id FROM partial_consents WHERE id=:id FOR NO KEY UPDATE",
                id=UUID(q["canonical_payload"]["consent_id"]),
            )
        )
    _check(u, p, q)
    _fresh(q["expires_at"] > u.now())
    if action == "PARTIAL_CONSENT":
        return _consent(u, p, q, listing, o)
    if action == "SUBMIT_OFFER":
        return _submit(u, p, q, listing)
    if not o:
        raise Fault("STALE", 409)
    if action == "APPROVE_OFFER":
        return _approve(u, p, q, o, listing)
    if action == "COUNTER_OFFER":
        _append_terms(u, p, q, o)
        u.run(
            """UPDATE offers SET current_terms_version=current_terms_version+1,
                 version=version+1 WHERE id=:id""",
            id=o["id"],
        )
        return _notify(u, p, q, o, "COUNTERED")
    require(action in CANCEL)
    state = "REJECTED" if action == "REJECT_OFFER" else "WITHDRAWN"
    u.run("UPDATE offers SET state=:state, version=version+1 WHERE id=:id", state=state, id=o["id"])
    return _notify(u, p, q, o, state)


handlers: HandlerMap = {
    kind: Handler(lock, valid, execute)
    for kind in (*CANCEL, "SUBMIT_OFFER", "COUNTER_OFFER", "PARTIAL_CONSENT", "APPROVE_OFFER")
}


def offer_state(u: Uow, p: Principal, offer_id: UUID) -> Row:
    o = _offer(u, p, offer_id)
    listing = _listing(u, o["listing_id"])
    terms = _terms(u, o)
    now = u.now()
    state = o["state"]
    if state == "OPEN" and listing["status"] == "SOLD_OUT":
        state = "CANCELLED"
    elif state == "OPEN" and now >= terms["expires_at"]:
        state = "EXPIRED"
    receipt_row = (
        u.one("SELECT id FROM agreements WHERE offer_id=:oid", oid=offer_id) if state == "COMMITTED" else None
    )
    buyer_ok = _approved(u, o, o["buyer_id"])
    seller_ok = _approved(u, o, o["seller_id"])
    active = state == "OPEN"
    public = _public(terms)
    can_counter = active and listing["status"] == "PUBLISHED" and now < listing["available_until"]
    can_approve = can_counter and not (buyer_ok if p.role == "BUYER" else seller_ok)
    extra: Row = {}
    stale = False
    need_consent = False
    if active:
        try:
            _validate_listing(listing, public, now)
            if p.role == "BUYER" and o["goal_id"]:
                goal = _goal(u, o["goal_id"], p.user_id)
                snapshot = _validate_goal(u, goal, listing, public)
                _fresh(all(snapshot[k] == terms[k] for k in snapshot))
                if terms["qty_kg"] < snapshot["reviewed_remaining_qty"]:
                    need_consent = not _matches(_bound(u, o), goal, snapshot, listing, public, now)
        except Fault:
            stale = True
    if p.role == "BUYER":
        extra.update(goal_id=o["goal_id"], stale=stale, consent_required=need_consent)
    return dict(
        id=offer_id,
        **_shared(listing, o["buyer_id"], o["buyer"]),
        version=o["version"],
        state=state,
        terms=public,
        buyer_approved=buyer_ok,
        seller_approved=seller_ok,
        agreement_id=receipt_row["id"] if receipt_row else None,
        can_counter=can_counter,
        can_approve=can_approve and not stale and not need_consent,
        can_reject=active and terms["proposer_id"] != p.user_id,
        can_withdraw=active and terms["proposer_id"] == p.user_id,
        **extra,
    )


def list_offers(u: Uow, p: Principal, cursor: UUID | None = None, limit: int = 50) -> Row:
    require(p.role in ("BUYER", "SELLER"), "FORBIDDEN", 403)
    rows = u.all(
        """SELECT id FROM offers WHERE (buyer_id=:actor OR seller_id=:actor)
             AND (CAST(:cursor AS uuid) IS NULL OR id<:cursor) ORDER BY id DESC LIMIT :limit""",
        actor=p.user_id,
        cursor=cursor,
        limit=limit + 1,
    )
    return {
        "items": [offer_state(u, p, r["id"]) for r in rows[:limit]],
        "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


def thread(u: Uow, p: Principal, offer_id: UUID) -> Row:
    versions = offer_state(u, p, offer_id)
    versions["versions"] = [
        _public(t)
        for t in u.all(
            """SELECT * FROM offer_terms WHERE offer_id=:oid
                      ORDER BY terms_version DESC""",
            oid=offer_id,
        )
    ]
    return versions


def receipt(u: Uow, p: Principal, agreement_id: UUID) -> Row:
    r = _must(
        u.one(
            """SELECT id,offer_id,committed_at,agreed_terms FROM agreements WHERE id=:id
           AND ((buyer_id=:actor AND :role='BUYER') OR (seller_id=:actor AND :role='SELLER'))""",
            id=agreement_id,
            actor=p.user_id,
            role=p.role,
        )
    )
    return {**r.pop("agreed_terms"), **r}
