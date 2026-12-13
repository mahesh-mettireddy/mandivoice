"""M08. Private user-entered quotes never become supply, offers or receipts."""

from typing import Any
from uuid import UUID

from pydantic import Field, StrictBool, field_validator

from commerce.allocation import Lot, QuoteLot, allocate
from commerce.procurement import Budget, Revision, Row, buyer, checked, commodity_names, validate_budget
from shared.core import Body, Money, Principal, Qty, Rate, Uow, canonical, require


class QuoteInput(Body):
    supplier_label: str = Field(min_length=1, max_length=100)
    qty_kg: Qty | None = None
    rate_paise_per_kg: Rate | None = None
    divisible: StrictBool | None = None

    @field_validator("supplier_label")
    @classmethod
    def label(cls, value: str) -> str:
        if not value.strip() or not value.isprintable():
            raise ValueError("Enter the supplier label")
        return value.strip()


class BatchInput(Body):
    commodity_id: UUID
    qty_kg: Qty | None = None
    budget_mode: Budget = "UNKNOWN"
    budget_paise: Money | None = None
    allow_multiple: StrictBool | None = None
    rows: list[QuoteInput] = Field(min_length=1, max_length=100)


class Edit(BatchInput):
    expected_version: Revision


class Confirm(Body):
    expected_version: Revision
    row_ids: list[UUID] = Field(min_length=1, max_length=100)


def _params(u: Uow, f: BatchInput) -> Row:
    commodity_names(u, f.commodity_id, None)
    validate_budget(f.budget_mode, f.budget_paise)
    context = f.model_dump(include={"qty_kg", "budget_mode", "budget_paise", "allow_multiple"})
    return {"commodity": f.commodity_id, "context": canonical(context)}


def _new_rows(u: Uow, bid: UUID, f: BatchInput) -> None:
    for index, r in enumerate(f.rows):
        u.run(
            """INSERT INTO quote_rows(batch_id,commodity_id,supplier_label,qty_kg,rate_paise_per_kg,divisible,
            declared_attributes) VALUES (:batch,:commodity,:supplier_label,:qty_kg,:rate_paise_per_kg,:divisible,
            CAST(:attrs AS jsonb))""",
            batch=bid,
            commodity=f.commodity_id,
            attrs=canonical({"position": index}),
            **r.model_dump(),
        )


def _batch(u: Uow, p: Principal, bid: UUID, *, lock: bool = False) -> Row:
    buyer(p)
    return checked(
        u.one(
            """SELECT id,commodity_id,context,status,version FROM quote_batches
                    WHERE id=:bid AND buyer_id=:actor AND status!='DISCARDED'"""
            + (" FOR NO KEY UPDATE" if lock else ""),
            bid=bid,
            actor=p.user_id,
        )
    )


def _view(u: Uow, batch: Row) -> Row:
    rows = u.all(
        """SELECT id,supplier_label,qty_kg,rate_paise_per_kg,divisible,confirmed
                FROM quote_rows WHERE batch_id=:bid ORDER BY declared_attributes->'position',id""",
        bid=batch["id"],
    )
    return {
        **batch,
        **batch["context"],
        **commodity_names(u, batch["commodity_id"], None),
        "rows": rows,
        "source": "PRIVATE_UNVERIFIED",
    }


def get(u: Uow, p: Principal, bid: UUID) -> Row:
    return _view(u, _batch(u, p, bid))


def batches(u: Uow, p: Principal, limit: int = 50, cursor: UUID | None = None) -> Row:
    buyer(p)
    rows = u.all(
        """SELECT id,commodity_id,context,status,version FROM quote_batches
            WHERE buyer_id=:actor AND status!='DISCARDED' AND (CAST(:cursor AS uuid) IS NULL OR id<:cursor)
            ORDER BY id DESC LIMIT :n""",
        actor=p.user_id,
        cursor=cursor,
        n=limit + 1,
    )
    return {
        "items": [_view(u, b) for b in rows[:limit]],
        "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


def create(u: Uow, p: Principal, f: BatchInput) -> Row:
    buyer(p)
    result = checked(
        u.one(
            """INSERT INTO quote_batches(buyer_id,commodity_id,context)
           VALUES (:actor,:commodity,CAST(:context AS jsonb)) RETURNING id""",
            actor=p.user_id,
            **_params(u, f),
        )
    )
    _new_rows(u, result["id"], f)
    return get(u, p, result["id"])


def patch(u: Uow, p: Principal, bid: UUID, f: Edit) -> Row:
    batch = _batch(u, p, bid, lock=True)
    require(batch["version"] == f.expected_version, "STALE", 409)
    params = _params(u, f)
    u.run(
        """UPDATE quote_batches SET commodity_id=:commodity,context=CAST(:context AS jsonb),
            version=version+1,status='DRAFT' WHERE id=:bid""",
        bid=bid,
        **params,
    )
    # This edit is a full replacement of private inputs. Invalidate every prior row confirmation.
    u.run("DELETE FROM quote_rows WHERE batch_id=:bid", bid=bid)
    _new_rows(u, bid, f)
    return get(u, p, bid)


def confirm(u: Uow, p: Principal, bid: UUID, f: Confirm) -> Row:
    batch = _batch(u, p, bid, lock=True)
    require(batch["version"] == f.expected_version, "STALE", 409)
    rows = u.all(
        """SELECT id FROM quote_rows WHERE batch_id=:bid AND commodity_id=:commodity AND id=ANY(:ids)
                       AND qty_kg IS NOT NULL AND rate_paise_per_kg IS NOT NULL AND divisible IS NOT NULL""",
        bid=bid,
        commodity=batch["commodity_id"],
        ids=f.row_ids,
    )
    require(len(rows) == len(f.row_ids), "INVALID_QUOTE_SELECTION")
    u.run("UPDATE quote_rows SET confirmed=true WHERE batch_id=:bid AND id=ANY(:ids)", bid=bid, ids=f.row_ids)
    u.run("UPDATE quote_batches SET version=version+1,status='CONFIRMED' WHERE id=:bid", bid=bid)
    return get(u, p, bid)


def discard(u: Uow, p: Principal, bid: UUID, expected_version: int) -> Row:
    current = _batch(u, p, bid, lock=True)
    require(current["version"] == expected_version, "STALE", 409)
    return checked(u.one(
        """UPDATE quote_batches SET status='DISCARDED',version=version+1
           WHERE id=:id AND buyer_id=:actor RETURNING id,version,status""", id=bid, actor=p.user_id,
    ))


def plan(u: Uow, p: Principal, bid: UUID, expected_version: int | None = None) -> Row:
    b = get(u, p, bid)
    require(expected_version in (None, b["version"]), "STALE", 409)
    require(
        b["status"] == "CONFIRMED"
        and b["budget_mode"] != "UNKNOWN"
        and b["qty_kg"]
        and b["allow_multiple"] is not None,
        "UNCONFIRMED_BATCH",
        409,
    )
    considered: dict[UUID, dict[str, Any]] = {}
    lots: list[Lot] = []
    for row in b["rows"]:
        i = row["id"]
        if not row["confirmed"]:
            state, reason = "UNKNOWN", "UNCONFIRMED_QUOTE"
        elif not row["divisible"]:
            state, reason = "EXCLUDED", "FIXED_PACK"
        else:
            state, reason = "COMPATIBLE", "USER_CONFIRMED"
            lots.append(QuoteLot(i, row["qty_kg"], row["rate_paise_per_kg"], b["version"]))
        considered[i] = {
            "quote_id": i,
            "supplier_label": row["supplier_label"],
            "stock_kg": row["qty_kg"],
            "rate_paise_per_kg": row["rate_paise_per_kg"],
            "divisible": row["divisible"],
            "eligibility": state,
            "reason": reason,
        }
    result = allocate(b["qty_kg"], b["budget_paise"], b["allow_multiple"], lots)
    result["selected"] = [{**considered[leg["quote_id"]], **leg} for leg in result["selected"]]
    result["limitations"].append("PRIVATE_UNVERIFIED")
    return {**result, "batch_id": bid, "version": b["version"], "inventory_kind": "QUOTE", "executable": False, "considered": list(considered.values())}
