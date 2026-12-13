"""M05. Sellers control asking prices. Only authenticated human decisions change public stock."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, StrictBool, StringConstraints

from authorization.review import event, prepare
from commerce.collection import window
from shared.core import Body, Fault, Principal, Qty, Rate, Uow, canonical, digest, goods_total, require

Record = dict[str, Any]
INDIA = ZoneInfo("Asia/Kolkata")
Pickup = Literal["BUYER_PICKUP", "SELLER_DELIVERY", "BOTH"]
Grade = Annotated[str, StringConstraints(min_length=1, max_length=80, strip_whitespace=True)]
Revision = Annotated[int, Field(strict=True, ge=1)]


class Review(Body):
    expected_revision: Revision


class DraftFields(Body):
    commodity_id: UUID | None = None
    variety_id: UUID | None = None
    declared_grade: Grade | None = None
    locality_id: UUID | None = None
    pickup_mode: Pickup | None = None
    ready_on: date | None = None
    available_until: AwareDatetime | None = None
    qty_kg: Qty | None = None
    ask_rate_paise_per_kg: Rate | None = None
    divisible: StrictBool | None = None


class DraftPatch(DraftFields, Review):
    pass


class Renew(Review):
    available_until: AwareDatetime


class Replace(Review):
    replacement: DraftFields


def _seller(p: Principal) -> None:
    require(p.role == "SELLER", "FORBIDDEN", 403)


def _required(row: Record | None) -> Record:
    if row is None:
        raise Fault("NOT_FOUND", 404)
    return row


def _resolve(u: Uow, fields: DraftFields) -> Record:
    result: Record = {}
    if fields.commodity_id:
        result.update(
            _required(
                u.one(
                    "SELECT canonical_name AS commodity FROM commodities WHERE id=:id AND enabled",
                    id=fields.commodity_id,
                )
            )
        )
    if fields.variety_id:
        require(fields.commodity_id, "COMMODITY_REQUIRED")
        result.update(
            _required(
                u.one(
                    "SELECT name AS variety FROM varieties WHERE id=:id AND commodity_id=:commodity",
                    id=fields.variety_id,
                    commodity=fields.commodity_id,
                )
            )
        )
    if fields.locality_id:
        result.update(
            _required(
                u.one("SELECT office_name,district,state FROM localities WHERE id=:id", id=fields.locality_id)
            )
        )
    if fields.available_until and fields.ready_on:
        require(
            fields.available_until > datetime.combine(fields.ready_on, datetime.min.time(), INDIA),
            "INVALID_AVAILABILITY",
        )
    return result


def _publication(u: Uow, fields: DraftFields) -> Record:
    if (
        not fields.commodity_id
        or not fields.locality_id
        or not fields.ready_on
        or not fields.available_until
        or not fields.pickup_mode
        or fields.divisible is None
        or not fields.qty_kg
        or not fields.ask_rate_paise_per_kg
    ):
        raise Fault("INCOMPLETE_LISTING")
    require(fields.available_until > u.now(), "EXPIRED", 409)
    return {
        **fields.model_dump(mode="json"),
        **_resolve(u, fields),
        "gross_paise": goods_total(fields.qty_kg, fields.ask_rate_paise_per_kg),
    }


def _stored(fields: DraftFields, origins: Record) -> str:
    # Server-only provenance shares the versioned JSON. Client DTOs cannot supply it.
    data = fields.model_dump(mode="json")
    if origins:
        data["_origins"] = origins
    return canonical(data)


def _unpack(row: Record) -> Record:
    origins = row["fields"].pop("_origins", None)
    if origins:
        row["origins"] = origins
    return row


def draft(u: Uow, p: Principal, fields: DraftFields, *, defaults: Record | None = None) -> Record:
    _seller(p)
    origins: Record = {}
    if defaults:
        values = fields.model_dump()
        for key in ("locality_id", "pickup_mode"):
            if key not in fields.model_fields_set and defaults.get(key) is not None:
                values[key] = defaults[key]
                origins[key] = "CONFIRMED_PROFILE"
        fields = DraftFields.model_validate(values)
    labels = _resolve(u, fields)
    row = _required(
        u.one(
            """INSERT INTO produce_drafts(seller_id,version,fields,state)
        VALUES (:actor,1,CAST(:fields AS jsonb),'DRAFT') RETURNING id,version,fields,state""",
            actor=p.user_id,
            fields=_stored(fields, origins),
        )
    )
    return {**labels, **_unpack(row), "locality_state": labels.get("state")}


def get_draft(u: Uow, p: Principal, id: UUID) -> Record:
    row = _required(
        u.one(
            """SELECT id,version,fields,state FROM produce_drafts
        WHERE id=:id AND seller_id=:actor""",
            id=id,
            actor=p.user_id,
        )
    )
    return _unpack(row)


def draft_view(u: Uow, p: Principal, id: UUID) -> Record:
    _seller(p)
    row = get_draft(u, p, id)
    require(row["state"] == "DRAFT", "STALE", 409)
    labels = _resolve(u, DraftFields.model_validate(row["fields"]))
    return {**labels, **row, "locality_state": labels.get("state")}


def patch(u: Uow, p: Principal, id: UUID, fields: DraftPatch) -> Record:
    _seller(p)
    current = get_draft(u, p, id)
    require(current["version"] == fields.expected_revision and current["state"] == "DRAFT", "STALE", 409)
    updates = fields.model_dump(exclude_unset=True, exclude={"expected_revision"})
    require(updates, "EMPTY_PATCH")
    merged = DraftFields.model_validate({**current["fields"], **updates})
    origins = {key: value for key, value in current.get("origins", {}).items()
               if current["fields"][key] == merged.model_dump(mode="json")[key]}
    labels = _resolve(u, merged)
    row = u.one(
        """UPDATE produce_drafts SET fields=CAST(:fields AS jsonb),version=version+1
       WHERE seller_id=:actor AND id=:id AND state='DRAFT' AND version=:version
       RETURNING id,version,fields,state""",
        fields=_stored(merged, origins),
        actor=p.user_id,
        id=id,
        version=fields.expected_revision,
    )
    if not row:
        raise Fault("STALE", 409)
    return {**labels, **_unpack(row), "locality_state": labels.get("state")}


def _page(rows: list[Record], limit: int) -> Record:
    return {"items": rows[:limit], "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}


def drafts(u: Uow, p: Principal, cursor: UUID | None = None, limit: int = 50) -> Record:
    _seller(p)
    rows = u.all(
        """SELECT d.id,d.version,d.fields,d.state,c.canonical_name AS commodity,v.name AS variety,
        l.office_name,l.district,l.state AS locality_state
        FROM produce_drafts d LEFT JOIN commodities c ON c.id=CAST(d.fields->>'commodity_id' AS uuid)
        LEFT JOIN varieties v ON v.id=CAST(d.fields->>'variety_id' AS uuid)
        LEFT JOIN localities l ON l.id=CAST(d.fields->>'locality_id' AS uuid)
        WHERE d.seller_id=:actor AND d.state='DRAFT' AND (CAST(:cursor AS uuid) IS NULL OR d.id>:cursor)
        ORDER BY d.id LIMIT :limit""",
        actor=p.user_id,
        cursor=cursor,
        limit=limit + 1,
    )
    return _page([_unpack(row) for row in rows], limit)


_LISTING = """SELECT l.id,l.seller_id,p.display_name AS seller_name,l.commodity_id,c.canonical_name AS commodity,
 l.variety_id,v.name AS variety,l.declared_grade,l.locality_id,b.office_name,b.district,b.state,
 l.pickup_mode,l.ready_on,l.available_until,l.confirmed_at,l.initial_qty_kg,l.remaining_qty_kg,
 l.ask_rate_paise_per_kg,l.divisible,l.version,CASE WHEN l.status='PUBLISHED' AND
 l.available_until<=clock_timestamp() THEN 'EXPIRED' ELSE l.status END AS status
 FROM listings l JOIN commodities c ON c.id=l.commodity_id LEFT JOIN varieties v ON v.id=l.variety_id
 JOIN localities b ON b.id=l.locality_id JOIN profiles p ON p.user_id=l.seller_id """


def listings(
    u: Uow,
    p: Principal,
    own: bool = False,
    commodity_id: UUID | None = None,
    locality_id: UUID | None = None,
    variety_id: UUID | None = None,
    seller_id: UUID | None = None,
    cursor: UUID | None = None,
    limit: int = 50,
) -> Record:
    if own:
        _seller(p)
        seller_id = p.user_id
    else:
        require(p.role in {"BUYER", "SELLER"}, "FORBIDDEN", 403)
    rows = u.all(
        _LISTING
        + """
        WHERE (:own OR (l.status='PUBLISHED' AND l.available_until>clock_timestamp() AND l.remaining_qty_kg>0))
        AND (CAST(:seller AS uuid) IS NULL OR l.seller_id=:seller)
        AND (CAST(:crop AS uuid) IS NULL OR l.commodity_id=:crop)
        AND (CAST(:locality AS uuid) IS NULL OR l.locality_id=:locality)
        AND (CAST(:variety AS uuid) IS NULL OR l.variety_id=:variety)
        AND (CAST(:cursor AS uuid) IS NULL OR l.id>:cursor)
        ORDER BY l.id LIMIT :limit""",
        own=own,
        seller=seller_id,
        crop=commodity_id,
        locality=locality_id,
        variety=variety_id,
        cursor=cursor,
        limit=limit + 1,
    )
    now = u.now()
    for row in rows[:limit]:
        dates = window(row["ready_on"], row["available_until"], now)
        if dates:
            row.update(earliest_pickup=dates[0], latest_pickup=dates[1])
    return _page(rows, limit)


def _draft_terms(u: Uow, fields: DraftFields, row: Record) -> Record:
    terms = _publication(u, fields)
    for key, label in (("locality_id", "locality_origin"), ("pickup_mode", "pickup_origin")):
        if key in row.get("origins", {}):
            terms[label] = row["origins"][key]
    return terms


def publish(u: Uow, p: Principal, id: UUID, review: Review) -> Record:
    _seller(p)
    row = get_draft(u, p, id)
    require(row["state"] == "DRAFT" and row["version"] == review.expected_revision, "STALE", 409)
    fields = DraftFields.model_validate(row["fields"])
    payload = _draft_terms(u, fields, row)
    return prepare(
        u,
        p,
        "PUBLISH_LISTING",
        "DRAFT",
        id,
        payload,
        {"draft": row["version"]},
        expires_at=fields.available_until,
    )


def matches_selection(
    u: Uow, p: Principal, id: UUID, version: int | None, commodity_id: UUID | None = None
) -> bool:
    require(p.role == "BUYER", "FORBIDDEN", 403)
    return bool(u.one(
        """SELECT id FROM listings WHERE id=:id AND version=:version
           AND (CAST(:crop AS uuid) IS NULL OR commodity_id=:crop)
           AND status='PUBLISHED' AND available_until>clock_timestamp() AND remaining_qty_kg>0""",
        id=id, version=version, crop=commodity_id,
    ))


def active_listing(u: Uow, p: Principal, id: UUID) -> Record:
    row = _required(u.one(_LISTING + " WHERE l.id=:id AND l.seller_id=:actor", id=id, actor=p.user_id))
    require(
        row["status"] == "PUBLISHED" and row["remaining_qty_kg"] > 0 and row["available_until"] > u.now(),
        "STALE",
        409,
    )
    return row


def _impact(u: Uow, id: UUID) -> tuple[int, str]:
    linked = u.all("SELECT id,version FROM offers WHERE listing_id=:id AND state='OPEN' ORDER BY id", id=id)
    return len(linked), digest(linked)


def change(u: Uow, p: Principal, id: UUID, review: Review, action: str = "CLOSE_LISTING") -> Record:
    _seller(p)
    row = active_listing(u, p, id)
    require(row["version"] == review.expected_revision, "STALE", 409)
    versions: Record = {"listing": row["version"]}
    payload: Record = {"current": row}
    if action == "RENEW_LISTING" and isinstance(review, Renew):
        require(review.available_until > row["available_until"], "NOT_EXTENSION")
        payload["available_until"] = review.available_until
    elif action in {"REPLACE_LISTING", "CLOSE_LISTING"}:
        payload["cancelled_open_offers"], versions["offers_hash"] = _impact(u, id)
        if action == "REPLACE_LISTING":
            if not isinstance(review, Replace):
                raise Fault("REPLACEMENT_REQUIRED")
            payload["replacement"] = _publication(u, review.replacement)
    else:
        raise Fault("INVALID_ACTION")
    expires = row["available_until"]
    if isinstance(review, Replace) and review.replacement.available_until:
        expires = min(expires, review.replacement.available_until)
    return prepare(u, p, action, "LISTING", id, payload, versions, listing_id=id, expires_at=expires)


def lock(u: Uow, p: Principal, q: Record) -> None:
    _seller(p)
    target = q["target_id"]
    if q["action_kind"] == "PUBLISH_LISTING":
        _required(
            u.one(
                "SELECT id FROM produce_drafts WHERE id=:id AND seller_id=:actor FOR NO KEY UPDATE",
                id=target,
                actor=p.user_id,
            )
        )
        return
    _required(
        u.one(
            "SELECT id FROM listings WHERE id=:id AND seller_id=:actor FOR NO KEY UPDATE",
            id=target,
            actor=p.user_id,
        )
    )
    if q["action_kind"] in {"CLOSE_LISTING", "REPLACE_LISTING"}:
        # C07 discovery after listing lock. Never lock buyer goals, even for linked offers.
        u.all(
            "SELECT id FROM offers WHERE listing_id=:id AND state='OPEN' ORDER BY id FOR NO KEY UPDATE",
            id=target,
        )
        u.all(
            """SELECT id FROM proposals WHERE listing_id=:id AND state='PENDING'
                 ORDER BY id FOR NO KEY UPDATE""",
            id=target,
        )


def valid(u: Uow, p: Principal, q: Record) -> bool:
    _seller(p)
    if q["actor_id"] != p.user_id:
        return False
    if q["target_kind"] != ("DRAFT" if q["action_kind"] == "PUBLISH_LISTING" else "LISTING"):
        return False
    target = q["target_id"]
    expected = q["expected_versions"]
    payload = q["canonical_payload"]
    if q["action_kind"] == "PUBLISH_LISTING":
        draft_row = get_draft(u, p, target)
        if draft_row["state"] != "DRAFT" or draft_row["version"] != expected["draft"]:
            return False
        fields = DraftFields.model_validate(draft_row["fields"])
        return canonical(_draft_terms(u, fields, draft_row)) == canonical(payload)
    if q["listing_id"] != target:
        return False
    row = active_listing(u, p, target)
    if row["version"] != expected["listing"]:
        return False
    if q["action_kind"] == "RENEW_LISTING":
        return bool(
            Renew(
                expected_revision=row["version"], available_until=payload["available_until"]
            ).available_until
            > row["available_until"]
        )
    if _impact(u, target)[1] != expected["offers_hash"]:
        return False
    if q["action_kind"] == "REPLACE_LISTING":
        replacement = payload["replacement"]
        fields = DraftFields.model_validate({k: replacement.get(k) for k in DraftFields.model_fields})
        return canonical(_publication(u, fields)) == canonical(replacement)
    return bool(q["action_kind"] == "CLOSE_LISTING")


def _insert(u: Uow, p: Principal, payload: Record, replaces: UUID | None = None) -> UUID:
    row = _required(
        u.one(
            """INSERT INTO listings(seller_id,commodity_id,variety_id,declared_grade,locality_id,pickup_mode,
        ready_on,available_until,confirmed_at,initial_qty_kg,remaining_qty_kg,ask_rate_paise_per_kg,divisible,
        status,version,replaces_listing_id) VALUES(:actor,:commodity_id,:variety_id,:declared_grade,:locality_id,
        :pickup_mode,:ready_on,:available_until,clock_timestamp(),:qty_kg,:qty_kg,:ask_rate_paise_per_kg,
        :divisible,'PUBLISHED',1,:replaces) RETURNING id""",
            actor=p.user_id,
            replaces=replaces,
            **payload,
        )
    )
    return UUID(str(row["id"]))


def execute(u: Uow, p: Principal, q: Record) -> Record:
    _seller(p)
    action = q["action_kind"]
    target = q["target_id"]
    payload = q["canonical_payload"]
    new_id = target
    if action == "PUBLISH_LISTING":
        new_id = _insert(u, p, payload)
        require(
            u.run(
                """UPDATE produce_drafts SET state='PUBLISHED',published_listing_id=:new_id,version=version+1
            WHERE id=:target AND seller_id=:actor AND state='DRAFT'""",
                new_id=new_id,
                target=target,
                actor=p.user_id,
            )
            == 1,
            "STALE",
            409,
        )
        status = "PUBLISHED"
    elif action == "RENEW_LISTING":
        require(
            u.run(
                """UPDATE listings SET available_until=:until,confirmed_at=clock_timestamp(),version=version+1
          WHERE id=:target AND seller_id=:actor AND status='PUBLISHED' AND available_until>clock_timestamp()""",
                until=payload["available_until"],
                target=target,
                actor=p.user_id,
            )
            == 1,
            "STALE",
            409,
        )
        status = "RENEWED"
    elif action in {"CLOSE_LISTING", "REPLACE_LISTING"}:
        require(
            u.run(
                """UPDATE listings SET status='CLOSED',version=version+1
          WHERE id=:target AND seller_id=:actor AND status='PUBLISHED' AND available_until>clock_timestamp()""",
                target=target,
                actor=p.user_id,
            )
            == 1,
            "STALE",
            409,
        )
        # Effective validity also follows listing status for late proposals and consents.
        cancelled = u.all(
            """UPDATE offers SET state='CANCELLED',version=version+1
            WHERE listing_id=:target AND state='OPEN' RETURNING id,buyer_id""",
            target=target,
        )
        for offer in cancelled:
            event(
                u,
                p.user_id,
                offer["buyer_id"],
                "OFFER_CANCELLED",
                "OFFER",
                offer["id"],
                {"status": "CANCELLED"},
                f"listing-closed:{offer['id']}",
            )
        if action == "REPLACE_LISTING":
            new_id = _insert(u, p, payload["replacement"], target)
            status = "REPLACED"
        else:
            status = "CLOSED"
    else:
        raise Fault("INVALID_ACTION")
    event(u, p.user_id, p.user_id, action, "LISTING", new_id, {"status": status}, f"listing:{q['id']}")
    return {"status": status, "listing_id": new_id}


def decrement(u: Uow, listing: Record, qty_kg: int) -> None:
    """M11 StockPort, caller owns UoW and listing lock."""
    require(type(qty_kg) is int and qty_kg > 0)
    require(
        u.run(
            """UPDATE listings SET remaining_qty_kg=remaining_qty_kg-:qty,
       status=CASE WHEN remaining_qty_kg=:qty THEN 'SOLD_OUT' ELSE 'PUBLISHED' END,version=version+1
       WHERE id=:id AND version=:version AND status='PUBLISHED' AND available_until>clock_timestamp()
       AND remaining_qty_kg>=:qty AND (divisible OR remaining_qty_kg=:qty)""",
            qty=qty_kg,
            id=listing["id"],
            version=listing["version"],
        )
        == 1,
        "STALE",
        409,
    )
