"""M06. Publication and closure are gated by the human review registry."""

from datetime import date
from uuid import UUID

from pydantic import AwareDatetime, field_validator

from authorization.review import Handler, HandlerMap, event, prepare
from commerce.procurement import IST, Pickup, Row, Scope, buyer, checked, commodity_names, locality_names
from shared.core import Body, Principal, Qty, Uow, canonical, require


class DemandInput(Body):
    commodity_id: UUID
    variety_id: UUID | None = None
    qty_kg: Qty
    locality_scope: Scope
    needed_by: date
    pickup_mode: Pickup
    expires_at: AwareDatetime

    @field_validator("needed_by", mode="before")
    @classmethod
    def iso_date(cls, v: object) -> object:
        if type(v) is date:
            return v
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError("Use YYYY-MM-DD")
        return date.fromisoformat(v)


def _display(u: Uow, f: DemandInput) -> Row:
    require(f.locality_scope.mode != "UNKNOWN", "CONFIRM_AREA")
    now = u.now()
    require(f.needed_by >= now.astimezone(IST).date() and f.expires_at > now, "EXPIRED", 409)
    return {
        **f.model_dump(mode="json"),
        **commodity_names(u, f.commodity_id, f.variety_id),
        "localities": locality_names(u, f.locality_scope),
    }


def publish(u: Uow, p: Principal, f: DemandInput) -> Row:
    buyer(p)
    public = _display(u, f)
    return prepare(u, p, "PUBLISH_DEMAND", "DEMAND", None, public, {}, expires_at=f.expires_at)


def _own(u: Uow, p: Principal, did: UUID, lock: bool = False) -> Row:
    buyer(p)
    return checked(
        u.one(
            """SELECT * FROM demands WHERE id=:did AND buyer_id=:uid"""
            + (" FOR NO KEY UPDATE" if lock else ""),
            did=did,
            uid=p.user_id,
        )
    )


def _fields(record: Row) -> DemandInput:
    return DemandInput.model_validate({k: record[k] for k in DemandInput.model_fields})


def close(u: Uow, p: Principal, did: UUID, revision: int) -> Row:
    row = _own(u, p, did)
    require(row["version"] == revision and row["status"] == "PUBLISHED", "STALE", 409)
    return prepare(
        u,
        p,
        "CLOSE_DEMAND",
        "DEMAND",
        did,
        _display(u, _fields(row)),
        {"version": revision},
        expires_at=row["expires_at"],
    )


def _lock(u: Uow, p: Principal, r: Row) -> None:
    buyer(p)
    if r["action_kind"] == "CLOSE_DEMAND":
        _own(u, p, r["target_id"], True)


def _valid(u: Uow, p: Principal, r: Row) -> bool:
    buyer(p)
    if r["actor_id"] != p.user_id or r["target_kind"] != "DEMAND":
        return False
    f = _fields(r["canonical_payload"])
    if canonical(_display(u, f)) != canonical(r["canonical_payload"]):
        return False
    if r["action_kind"] == "PUBLISH_DEMAND":
        return r["target_id"] is None
    row = _own(u, p, r["target_id"])
    return (
        row["status"] == "PUBLISHED"
        and row["version"] == r["expected_versions"]["version"]
        and _fields(row) == f
    )


def _execute(u: Uow, p: Principal, r: Row) -> Row:
    require(_valid(u, p, r), "STALE", 409)
    f = _fields(r["canonical_payload"])
    if r["action_kind"] == "PUBLISH_DEMAND":
        done = checked(
            u.one(
                """INSERT INTO demands(buyer_id,commodity_id,variety_id,qty_kg,
                  locality_scope,needed_by,pickup_mode,expires_at)
               VALUES (:actor,:commodity_id,:variety_id,:qty_kg,CAST(:scope AS jsonb),:needed_by,:pickup_mode,:expires_at)
               RETURNING id,status""",
                actor=p.user_id,
                scope=canonical(f.locality_scope),
                **f.model_dump(exclude={"locality_scope"}),
            )
        )
    else:
        done = checked(
            u.one(
                """UPDATE demands SET status='CLOSED',version=version+1
                  WHERE id=:did AND buyer_id=:actor AND status='PUBLISHED' AND expires_at>clock_timestamp()
                  RETURNING id,status""",
                did=r["target_id"],
                actor=p.user_id,
            )
        )
    event(u, p.user_id, p.user_id, "DEMAND_" + done["status"], "DEMAND", done["id"], {}, str(r["id"]))
    return {"demand_id": done["id"], "status": done["status"]}


handlers: HandlerMap = {k: Handler(_lock, _valid, _execute) for k in ("PUBLISH_DEMAND", "CLOSE_DEMAND")}


def browse(
    u: Uow,
    p: Principal,
    limit: int = 50,
    cursor: UUID | None = None,
    *,
    own: bool = False,
    opportunities: bool = False,
    commodity_id: UUID | None = None,
) -> Row:
    require(p.role in ("BUYER", "SELLER"), "FORBIDDEN", 403)
    if own:
        buyer(p)
    if opportunities:
        require(p.role == "SELLER", "FORBIDDEN", 403)
    sql = """SELECT d.id,d.version,d.commodity_id,c.canonical_name AS commodity,d.variety_id,v.name AS variety,
           d.qty_kg,d.locality_scope,d.needed_by,d.pickup_mode,d.expires_at,
           CASE WHEN d.status='PUBLISHED' AND (d.expires_at<=clock_timestamp() OR d.needed_by<:today)
           THEN 'EXPIRED' ELSE d.status END AS status
           FROM demands d JOIN commodities c ON d.commodity_id=c.id
           LEFT JOIN varieties v ON d.variety_id=v.id
           WHERE (CAST(:cursor AS uuid) IS NULL OR d.id<:cursor)
           AND (CAST(:cid AS uuid) IS NULL OR d.commodity_id=:cid)"""
    if own:
        sql += " AND d.buyer_id=:actor"
    else:
        sql += " AND d.status='PUBLISHED' AND d.expires_at>clock_timestamp() AND d.needed_by>=:today"
    if opportunities:
        # EXISTS preserves one demand per opportunity even with multiple matching lots.
        sql += """ AND EXISTS (SELECT 1 FROM listings l WHERE l.seller_id=:actor AND l.status='PUBLISHED'
              AND l.commodity_id=d.commodity_id AND (d.variety_id IS NULL OR l.variety_id=d.variety_id)
              AND l.ready_on<=d.needed_by AND l.available_until>clock_timestamp() AND l.remaining_qty_kg>0
              AND (d.pickup_mode='BOTH' OR l.pickup_mode='BOTH' OR d.pickup_mode=l.pickup_mode)
              AND (d.locality_scope->>'mode'='ANY' OR jsonb_exists(d.locality_scope->'locality_ids',CAST(l.locality_id AS text))))"""
    rows = u.all(
        sql + " ORDER BY d.id DESC LIMIT :n",
        actor=p.user_id,
        cursor=cursor,
        cid=commodity_id,
        today=u.now().astimezone(IST).date(),
        n=limit + 1,
    )
    for row in rows[:limit]:
        row["localities"] = locality_names(u, Scope.model_validate(row["locality_scope"]))
    return {"items": rows[:limit], "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}
