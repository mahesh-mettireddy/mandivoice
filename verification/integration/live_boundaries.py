"""Independent application checks sharing the commercial suite's scoped actors."""

from decimal import Decimal

from verification.oracle import models as oracle
from verification.market.validator import (
    validate_snapshot_integrity,
    convert_price_to_paise_per_kg,
)
from .live_commerce import expect
from .live_identity import observation


def bounds(t):
    from shared.core import goods_total

    expect(
        goods_total(oracle.MAX_QTY_KG, oracle.MAX_RATE_PAISE) == oracle.MAX_MONEY_PAISE,
        "Maximum valid amount rejected",
    )
    goal = dict(
        commodity_id=t.crop,
        qty_kg=300,
        pickup_mode="BUYER_PICKUP",
        locality_scope={"mode": "ANY"},
        grade_policy={"mode": "ANY"},
        needed_by=t.pickup,
        allow_multiple=True,
        budget_mode="CAPPED",
        budget_paise=750000,
        supplier_mode="ONLY",
        supplier_ids=[t.s["user_id"]],
        status="ACTIVE",
    )
    # Establish that the three unmodified payloads reach review or draft creation.
    routes = [
        (t.seller, "/seller/drafts", t.lot_fields(), "ask_rate_paise_per_kg"),
        (t.buyer, "/buyer/goals", goal, "budget_paise"),
        (
            t.buyer,
            "/offers/standalone-review",
            dict(t.terms(), independent=True),
            "rate_paise_per_kg",
        ),
    ]
    for actor, path, body, _ in routes:
        t.post(actor, path, body)
    t.post(t.buyer, "/buyer/goals", dict(goal, budget_paise=0))

    def state():
        return t.one(
            """SELECT (SELECT count(*) FROM produce_drafts WHERE seller_id=%s) AS drafts,
                    (SELECT count(*) FROM buyer_goals WHERE buyer_id=%s) AS goals,
                    (SELECT count(*) FROM proposals WHERE actor_id=%s) AS proposals""",
            t.s["user_id"],
            t.b["user_id"],
            t.b["user_id"],
        ), t.stock(t.lot)

    before = state()
    statuses = []
    for actor, path, body, money in routes:
        for field in ("qty_kg", money):
            budget = field == "budget_paise"
            limit = (
                oracle.MAX_MONEY_PAISE
                if budget
                else oracle.MAX_QTY_KG
                if field == "qty_kg"
                else oracle.MAX_RATE_PAISE
            )
            invalid = [True, 1.0, "1", -1, limit + 1, oracle.JS_MAX_SAFE_INTEGER + 1]
            if not budget:
                invalid.append(0)
            for value in invalid:
                response = t.send(actor, path, {**body, field: value})
                expect(
                    response.status == 422,
                    "Numeric boundary did not reject malformed input",
                )
                statuses.append(response.status)
    expect(state() == before, "Rejected payload mutated scoped records")
    return observation(
        "invalid_trade_inputs_rejected", 41, statuses.count(422), statuses
    )


def conversions(t):
    from intelligence.numbers import mentions
    from intelligence.contracts import Clarify
    from market.reference import paise_per_kg

    values = []
    for raw, unit in [
        ("1", "quintal"),
        ("0.01", "quintal"),
        ("2.5", "quintal"),
        ("1000000", "kg"),
    ]:
        (item,) = mentions(f"{raw} {unit}")
        expect(
            item.field == "qty_kg"
            and item.value == oracle.convert_qty_to_whole_kg(raw, unit),
            "Inexact trade quantity",
        )
        values.append(item.value)
    for raw in ["0.01", "9.3", "23.75", "10000.00"]:
        (item,) = mentions(f"₹{raw} per kg")
        expect(
            item.field == "rate_paise_per_kg"
            and item.value == oracle.parse_rupees_to_paise(raw),
            "Inexact INR amount",
        )
        values.append(item.value)
    for invalid in ["1.02 kg", "0.001 quintal", "₹1.001 per kg", "budget ₹1.000"]:
        try:
            mentions(invalid)
        except Clarify:
            continue
        raise AssertionError("Unsupported precision accepted")
    for raw in ["20.49", "20.50", "20.51"]:
        expect(
            paise_per_kg(Decimal(raw)) == convert_price_to_paise_per_kg(raw),
            "Incorrect reference rounding",
        )
    return observation(
        "whole_kg_and_paise", [100, 1, 250, 1000000, 1, 930, 2375, 1000000], values, []
    )


def snapshot_rows(t, snapshot, stamp):
    from adapters.farmer_data import parse

    report = validate_snapshot_integrity(
        snapshot, reference_date=stamp.date()
    ).schema_validity
    expect(
        (report["total_rows"], report["usable_rows"], report["unusable_sub_paisa_rows"])
        == (5704, 5700, 4),
        "Unexpected independent snapshot counts",
    )
    expected = {}
    flagged = 0
    for row in snapshot.rows:
        try:
            item = parse(row, stamp)
        except ValueError as exc:
            expect(
                str(exc) == "sub-paise observation"
                and min(
                    Decimal(str(row[k + "_price"])) for k in ("min", "modal", "max")
                )
                == Decimal("0.01"),
                "Unexpected ingestion rejection",
            )
            flagged += 1
            continue
        prices = tuple(
            convert_price_to_paise_per_kg(row[k + "_price"])
            for k in ("min", "modal", "max")
        )
        expect(
            prices == (item["low"], item["modal"], item["high"]),
            "Ingestion unit mismatch",
        )
        expected[item["record_key"]] = prices
    expect(
        len(expected) == 5700 and flagged == 4,
        "Production ingestion diverged from validator",
    )
    with t.connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute(
            """SELECT source_record_key AS key, min_paise_per_kg AS low,
             modal_paise_per_kg AS modal, max_paise_per_kg AS high FROM market_observations
             WHERE source=%s AND retrieved_at=%s""",
            (snapshot.manifest.source, stamp),
        ).fetchall()
    expect(
        {r["key"]: (r["low"], r["modal"], r["high"]) for r in rows} == expected,
        "Stored observations diverged",
    )
    return observation("verified_snapshot_rows", 5700, len(rows), [])
