"""M07. Buyer-owned goals and advisory plans. Only the agreement ledger consumes limits."""

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, StrictBool, ValidationError, field_validator

from commerce.allocation import MAX_LOTS, ListingLot, Lot, allocate
from commerce.collection import compatible, window
from shared.core import Body, Fault, Money, Principal, Qty, Uow, canonical, require

Row = dict[str, Any]
Pickup = Literal["BUYER_PICKUP", "SELLER_DELIVERY", "BOTH"]
Budget = Literal["UNKNOWN", "CAPPED", "UNLIMITED"]
Revision = Annotated[int, Field(strict=True, ge=1)]
IST = ZoneInfo("Asia/Kolkata")


class Scope(Body):
    mode: Literal["ANY", "ONLY", "UNKNOWN"]
    locality_ids: list[UUID] = Field(default_factory=list, max_length=100)


class Grade(Body):
    mode: Literal["ANY", "EXACT", "UNKNOWN"]
    grade: str | None = Field(default=None, min_length=1, max_length=100)


class GoalInput(Body):
    commodity_id: UUID | None = None
    variety_id: UUID | None = None
    qty_kg: Qty | None = None
    budget_mode: Budget = "UNKNOWN"
    budget_paise: Money | None = None
    locality_scope: Scope = Field(default_factory=lambda: Scope(mode="UNKNOWN"))
    needed_by: date | None = None
    pickup_mode: Pickup | None = None
    grade_policy: Grade = Field(default_factory=lambda: Grade(mode="UNKNOWN"))
    allow_multiple: StrictBool | None = None
    supplier_mode: Literal["ANY", "ONLY", "EXCLUDE"] = "ANY"
    supplier_ids: list[UUID] = Field(default_factory=list, max_length=100)
    status: Literal["DRAFT", "ACTIVE", "CLOSED"] = "DRAFT"

    @field_validator("needed_by", mode="before")
    @classmethod
    def valid_date(cls, value: object) -> object:
        if (
            value is not None
            and type(value) is not date
            and not (isinstance(value, str) and len(value) == 10 and value[4] == value[7] == "-")
        ):
            raise ValueError("ISO date required")
        return value


class GoalPatch(GoalInput):
    expected_revision: Revision


def buyer(p: Principal) -> None:
    require(p.role == "BUYER", "FORBIDDEN", 403)


def checked(row: Row | None) -> Row:
    if row is None:
        raise Fault("NOT_FOUND", 404)
    return row


def validate_budget(mode: Budget, cap: int | None) -> None:
    require((mode == "CAPPED") == (cap is not None), "BUDGET_MODE_MISMATCH")


def locality_names(u: Uow, scope: Scope) -> list[Row]:
    require((scope.mode == "ONLY") == bool(scope.locality_ids), "INVALID_LOCALITY_SCOPE")
    if not scope.locality_ids:
        return []
    rows = u.all(
        """SELECT id,office_name,district,state,pin FROM localities
             WHERE id=ANY(:ids) ORDER BY id""",
        ids=scope.locality_ids,
    )
    require(len(rows) == len(scope.locality_ids), "INVALID_LOCALITY")
    return rows


def commodity_names(u: Uow, commodity: UUID | None, variety: UUID | None) -> Row:
    if commodity is None:
        require(variety is None, "MISSING_COMMODITY")
        return {"commodity": None, "variety": None}
    names = u.one(
        """SELECT c.canonical_name AS commodity,v.name AS variety FROM commodities c
             LEFT JOIN varieties v ON v.commodity_id=c.id AND v.id=:variety
             WHERE c.id=:commodity AND c.enabled""",
        commodity=commodity,
        variety=variety,
    )
    if names is None or (variety and names["variety"] is None):
        raise Fault("INVALID_COMMODITY_OR_VARIETY")
    return names


def _suppliers(u: Uow, ids: list[UUID], *, strict: bool = True) -> list[Row]:
    if not ids:
        return []
    extra = (
        " AND s.enabled AND EXISTS (SELECT 1 FROM listings l WHERE l.seller_id=p.user_id)"
        if strict
        else ""
    )
    rows = u.all(
        f"""SELECT p.user_id AS id,p.display_name FROM profiles p JOIN users s ON p.user_id=s.id
                  WHERE p.user_id=ANY(:ids) AND s.role='SELLER'{extra}
                  ORDER BY p.user_id""",
        ids=ids,
    )
    if strict:
        require(len(rows) == len(ids), "INVALID_SUPPLIER")
    return rows


def _validate(u: Uow, f: GoalInput, *, check_suppliers: bool = True) -> None:
    validate_budget(f.budget_mode, f.budget_paise)
    require((f.supplier_mode == "ANY") == (not f.supplier_ids), "INVALID_SUPPLIER_SCOPE")
    require(
        (f.grade_policy.mode == "EXACT") == bool((f.grade_policy.grade or "").strip()), "INVALID_GRADE_POLICY"
    )
    if f.status == "ACTIVE":
        require(
            f.commodity_id
            and f.qty_kg
            and f.needed_by
            and f.pickup_mode
            and f.allow_multiple is not None
            and f.budget_mode != "UNKNOWN"
            and f.grade_policy.mode != "UNKNOWN"
            and f.locality_scope.mode != "UNKNOWN",
            "UNCONFIRMED_GOAL",
        )
        if f.needed_by is None or f.needed_by < u.now().astimezone(IST).date():
            raise Fault("DATE_PASSED")
    commodity_names(u, f.commodity_id, f.variety_id)
    locality_names(u, f.locality_scope)
    if check_suppliers:
        _suppliers(u, f.supplier_ids)


def _params(f: GoalInput) -> Row:
    return {
        **f.model_dump(exclude={"supplier_ids"}),
        "locality_scope": canonical(f.locality_scope),
        "grade_policy": canonical(f.grade_policy),
    }


def _set_suppliers(u: Uow, gid: UUID, ids: list[UUID]) -> None:
    u.run("DELETE FROM goal_suppliers WHERE goal_id=:gid", gid=gid)
    for seller in sorted(ids):
        u.run("INSERT INTO goal_suppliers(goal_id,seller_id) VALUES (:gid,:seller)", gid=gid, seller=seller)


def create(u: Uow, p: Principal, f: GoalInput, *, cloned_from: UUID | None = None) -> Row:
    buyer(p)
    require(f.status != "CLOSED", "INVALID_GOAL_STATE")
    _validate(u, f)
    goal = checked(
        u.one(
            """INSERT INTO buyer_goals(buyer_id,commodity_id,variety_id,qty_kg,
            budget_mode,budget_paise,locality_scope,needed_by,pickup_mode,grade_policy,
            allow_multiple,supplier_mode,status,cloned_from_id)
            VALUES (:buyer,:commodity_id,:variety_id,:qty_kg,:budget_mode,:budget_paise,
            CAST(:locality_scope AS jsonb),:needed_by,:pickup_mode,CAST(:grade_policy AS jsonb),
            :allow_multiple,:supplier_mode,:status,:origin) RETURNING *""",
            buyer=p.user_id,
            origin=cloned_from,
            **_params(f),
        )
    )
    _set_suppliers(u, goal["id"], f.supplier_ids)
    return _project(u, goal)


def _goal(u: Uow, p: Principal, gid: UUID, *, lock: bool = False) -> Row:
    buyer(p)
    return checked(
        u.one(
            "SELECT * FROM buyer_goals WHERE id=:gid AND buyer_id=:actor"
            + (" FOR NO KEY UPDATE" if lock else ""),
            gid=gid,
            actor=p.user_id,
        )
    )


def _seller_ids(u: Uow, gid: UUID) -> list[UUID]:
    return [
        r["seller_id"]
        for r in u.all("SELECT seller_id FROM goal_suppliers WHERE goal_id=:id ORDER BY seller_id", id=gid)
    ]


def progress(u: Uow, goal: Row) -> Row:
    """Call after acquiring the goal lock for any consequential operation."""
    totals = checked(
        u.one(
            """SELECT COALESCE(SUM(qty_kg),0) AS qty, COALESCE(SUM(total_paise),0) AS spent
        FROM agreements WHERE goal_id=:id""",
            id=goal["id"],
        )
    )
    qty, paid = int(totals["qty"]), int(totals["spent"])
    return {
        "committed_qty_kg": qty,
        "committed_paise": paid,
        "remaining_qty_kg": goal["qty_kg"] - qty if goal["qty_kg"] is not None else None,
        "remaining_budget_paise": goal["budget_paise"] - paid if goal["budget_mode"] == "CAPPED" else None,
    }


def _project(u: Uow, goal: Row) -> Row:
    supplier_ids = goal["supplier_ids"] if "supplier_ids" in goal else _seller_ids(u, goal["id"])
    stats = progress(u, goal)
    # Open terms are informational, even if renewed stock or a later goal edit invalidates them.
    open_terms = checked(
        u.one(
            """SELECT COALESCE(SUM(t.qty_kg),0) AS qty, COALESCE(SUM(t.total_paise),0) AS cost
        FROM offers o JOIN offer_terms t ON t.offer_id=o.id AND t.terms_version=o.current_terms_version
        WHERE o.goal_id=:id AND o.state='OPEN' AND t.expires_at>clock_timestamp()""",
            id=goal["id"],
        )
    )
    pending = int(open_terms["cost"])
    require(pending <= 9_007_199_254_740_991, "AMOUNT_LIMIT")
    stats.update(pending_qty_kg=int(open_terms["qty"]), pending_paise=pending)
    return {
        **goal,
        **commodity_names(u, goal["commodity_id"], goal["variety_id"]),
        "suppliers": _suppliers(u, supplier_ids, strict=False),
        "supplier_ids": supplier_ids,
        "localities": locality_names(u, Scope.model_validate(goal["locality_scope"])),
        "progress": stats,
    }


def get_goal(u: Uow, p: Principal, gid: UUID) -> Row:
    return _project(u, _goal(u, p, gid))


def goals(u: Uow, p: Principal, limit: int = 50, cursor: UUID | None = None) -> Row:
    buyer(p)
    rows = u.all(
        """SELECT * FROM buyer_goals WHERE buyer_id=:actor
                 AND (CAST(:cursor AS uuid) IS NULL OR id<:cursor) ORDER BY id DESC LIMIT :n""",
        actor=p.user_id,
        cursor=cursor,
        n=limit + 1,
    )
    return {
        "items": [_project(u, g) for g in rows[:limit]],
        "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


def _input(u: Uow, g: Row) -> Row:
    return {
        **{k: g[k] for k in GoalInput.model_fields if k != "supplier_ids"},
        "supplier_ids": _seller_ids(u, g["id"]),
    }


def clone(u: Uow, p: Principal, gid: UUID, expected_revision: int) -> Row:
    old = _goal(u, p, gid, lock=True)
    require(old["revision"] == expected_revision, "STALE", 409)
    fields = _input(u, old)
    if fields["supplier_ids"] and fields["supplier_mode"] == "EXCLUDE":
        active_ids = [
            row["user_id"]
            for row in u.all(
                """SELECT p.user_id FROM profiles p JOIN users s ON p.user_id=s.id
                   WHERE p.user_id=ANY(:ids) AND s.role='SELLER' AND s.enabled
                     AND EXISTS (SELECT 1 FROM listings l WHERE l.seller_id=p.user_id)
                   ORDER BY p.user_id""",
                ids=fields["supplier_ids"],
            )
        ]
        fields["supplier_ids"] = active_ids
        if not active_ids:
            fields["supplier_mode"] = "ANY"
    fields.update(status="DRAFT", budget_mode="UNKNOWN", budget_paise=None, needed_by=None)
    return create(u, p, GoalInput.model_validate(fields), cloned_from=gid)


def _revise(u: Uow, old: Row, change: GoalPatch) -> GoalInput:
    require(old["revision"] == change.expected_revision, "STALE", 409)
    require(old["status"] != "CLOSED", "GOAL_CLOSED", 409)
    delta = change.model_dump(exclude_unset=True, exclude={"expected_revision"})
    require(delta, "EMPTY_PATCH")
    try:
        f = GoalInput.model_validate({**_input(u, old), **delta})
    except ValidationError as exc:
        raise Fault("INVALID_GOAL") from exc
    require(not (old["status"] == "ACTIVE" and f.status == "DRAFT"), "INVALID_GOAL_STATE")
    if f.status == "CLOSED":
        require(set(delta) == {"status"}, "CLOSE_SEPARATELY")
        return f
    _validate(u, f, check_suppliers=bool({"supplier_mode", "supplier_ids"} & delta.keys()))
    stats = progress(u, old)
    if stats["committed_qty_kg"]:
        require(
            f.commodity_id == old["commodity_id"]
            and f.qty_kg is not None
            and f.qty_kg >= stats["committed_qty_kg"]
            and (
                f.budget_mode == "UNLIMITED"
                or f.budget_paise is not None
                and f.budget_paise >= stats["committed_paise"]
            ),
            "COMMITTED_LIMIT",
            409,
        )
        if not f.allow_multiple:
            count = checked(
                u.one(
                    "SELECT COUNT(DISTINCT listing_id) AS n FROM agreements WHERE goal_id=:id", id=old["id"]
                )
            )
            require(count["n"] <= 1, "MULTIPLE_LOTS_COMMITTED", 409)
    return f


def patch(u: Uow, p: Principal, gid: UUID, change: GoalPatch) -> Row:
    old = _goal(u, p, gid, lock=True)
    f = _revise(u, old, change)
    updated = checked(
        u.one(
            """UPDATE buyer_goals SET commodity_id=:commodity_id,variety_id=:variety_id,
        qty_kg=:qty_kg,budget_mode=:budget_mode,budget_paise=:budget_paise,locality_scope=CAST(:locality_scope AS jsonb),
        needed_by=:needed_by,pickup_mode=:pickup_mode,grade_policy=CAST(:grade_policy AS jsonb),
        allow_multiple=:allow_multiple,supplier_mode=:supplier_mode,status=:status,revision=revision+1
        WHERE id=:gid AND revision=:revision RETURNING *""",
            gid=gid,
            revision=change.expected_revision,
            **_params(f),
        )
    )
    if {"supplier_mode", "supplier_ids"} & change.model_fields_set:
        _set_suppliers(u, gid, f.supplier_ids)
    return _project(u, updated)


def _committed_lots(u: Uow, g: Row) -> set[UUID]:
    if g["allow_multiple"] is not False:
        return set()
    return {
        row["listing_id"]
        for row in u.all("SELECT DISTINCT listing_id FROM agreements WHERE goal_id=:id", id=g["id"])
    }


def classify(
    goal: Row, listing: Row, now: datetime, sellers: set[UUID], committed_lots: set[UUID]
) -> tuple[str, str]:
    """Public supply evidence plus one buyer's explicit constraints, never a public projection."""
    if goal["status"] != "ACTIVE":
        return "EXCLUDED", "INACTIVE_GOAL"
    if (
        listing["status"] != "PUBLISHED"
        or listing["remaining_qty_kg"] <= 0
        or listing["available_until"] <= now
    ):
        return "EXCLUDED", "UNAVAILABLE"
    if listing["commodity_id"] != goal["commodity_id"]:
        return "EXCLUDED", "COMMODITY"
    if not listing["divisible"]:
        return "EXCLUDED", "FIXED_PACK"
    if committed_lots and listing["id"] not in committed_lots:
        return "EXCLUDED", "SINGLE_LOT"
    member = listing["seller_id"] in sellers
    if goal["supplier_mode"] == "ONLY" and not member or goal["supplier_mode"] == "EXCLUDE" and member:
        return "EXCLUDED", "SUPPLIER_SCOPE"
    scope = goal["locality_scope"]
    if scope.get("mode") not in {"ONLY", "ANY"} or not listing.get("locality_id"):
        return "UNKNOWN", "LOCALITY"
    if scope["mode"] == "ONLY" and str(listing["locality_id"]) not in {
        str(id_) for id_ in scope["locality_ids"]
    }:
        return "EXCLUDED", "LOCALITY"
    if not listing.get("ready_on") or not goal.get("needed_by"):
        return "UNKNOWN", "READINESS"
    if not window(listing["ready_on"], listing["available_until"], now, goal["needed_by"]):
        return "EXCLUDED", "READINESS"
    if not listing.get("pickup_mode") or not goal.get("pickup_mode"):
        return "UNKNOWN", "PICKUP"
    if not compatible(listing["pickup_mode"], goal["pickup_mode"]):
        return "EXCLUDED", "PICKUP"
    if goal["variety_id"]:
        if not listing.get("variety_id"):
            return "UNKNOWN", "VARIETY"
        if listing["variety_id"] != goal["variety_id"]:
            return "EXCLUDED", "VARIETY"
    policy = goal["grade_policy"]
    if policy.get("mode") != "ANY":
        if not listing.get("declared_grade") or policy.get("mode") != "EXACT" or not policy.get("grade"):
            return "UNKNOWN", "GRADE"
        if listing["declared_grade"].strip().casefold() != policy["grade"].strip().casefold():
            return "EXCLUDED", "GRADE"
    return "COMPATIBLE", "DECLARED_ATTRIBUTES_ONLY"


def eligibility(u: Uow, goal: Row, listing: Row) -> tuple[str, str]:
    return classify(goal, listing, u.now(), set(_seller_ids(u, goal["id"])), _committed_lots(u, goal))


def _calculate(u: Uow, goal: Row) -> Row:
    require(
        goal["status"] == "ACTIVE" and goal["budget_mode"] in ("CAPPED", "UNLIMITED"), "UNCONFIRMED_GOAL", 409
    )
    require(goal["needed_by"] >= u.now().astimezone(IST).date(), "DATE_PASSED", 409)
    progress_view = goal["progress"]
    listings = u.all(
        """SELECT l.id,l.seller_id,l.commodity_id,l.variety_id,l.declared_grade,
                      l.locality_id,l.ready_on,l.available_until,l.remaining_qty_kg,l.ask_rate_paise_per_kg,
                      l.status,l.divisible,l.pickup_mode,l.version,p.display_name AS seller_name,
                      loc.office_name,loc.district,loc.state,v.name AS variety
        FROM listings l JOIN profiles p ON l.seller_id=p.user_id JOIN localities loc ON loc.id=l.locality_id
        LEFT JOIN varieties v ON v.id=l.variety_id
        WHERE l.commodity_id=:cid AND l.status='PUBLISHED' AND l.available_until>clock_timestamp()
        ORDER BY l.id LIMIT :n""",
        cid=goal["commodity_id"],
        n=MAX_LOTS + 1,
    )
    require(len(listings) <= MAX_LOTS, "NARROW_SEARCH")
    suppliers = set(goal["supplier_ids"])
    existing = _committed_lots(u, goal)
    now = u.now()
    candidates: dict[UUID, Row] = {}
    lots: list[Lot] = []
    for listing in listings:
        state, reason = classify(goal, listing, now, suppliers, existing)
        lid = listing.pop("id")
        stock = listing.pop("remaining_qty_kg")
        rate = listing.pop("ask_rate_paise_per_kg")
        candidates[lid] = dict(
            listing, listing_id=lid, stock_kg=stock, rate_paise_per_kg=rate, eligibility=state, reason=reason
        )
        if state == "COMPATIBLE":
            dates = window(listing["ready_on"], listing["available_until"], now, goal["needed_by"])
            if dates is None:
                raise Fault("STALE", 409)
            candidates[lid].update(earliest_pickup=dates[0], latest_pickup=dates[1])
            lots.append(ListingLot(lid, stock, rate, listing["version"]))
    result = allocate(
        progress_view["remaining_qty_kg"],
        progress_view["remaining_budget_paise"],
        goal["allow_multiple"],
        lots,
    )
    result["selected"] = [{**candidates[leg["listing_id"]], **leg} for leg in result["selected"]]
    result.update(goal=goal, considered=list(candidates.values()), inventory_kind="LISTING")
    return result


def plan(u: Uow, p: Principal, gid: UUID) -> Row:
    return _calculate(u, get_goal(u, p, gid))


def preview(u: Uow, p: Principal, gid: UUID, change: GoalPatch) -> Row:
    old = _goal(u, p, gid)
    f = _revise(u, old, change)
    hypothetical = {**old, **f.model_dump()}
    result = _calculate(u, _project(u, hypothetical))
    # A higher cap cannot make missing stock or incompatible suppliers available.
    return {
        **result,
        "preview": True,
        "read_only": True,
        "additional_budget_completes_goal": result["extra_budget_paise"] is not None,
    }
