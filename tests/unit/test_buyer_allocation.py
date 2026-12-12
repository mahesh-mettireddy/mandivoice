"""C08/G05 independent small exhaustive optimization and safety regressions."""

from datetime import UTC, datetime, timedelta
from itertools import product
from uuid import UUID, uuid4

import pytest
from commerce.allocation import ListingLot, QuoteLot, allocate
from commerce.comparisons import Comparison, compare
from commerce.procurement import GoalInput, classify
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from shared.core import MAX_MONEY_PAISE, Fault, Principal, goods_total

from verification.oracle.models import BudgetMode, ExecutableLot, SplitMode
from verification.oracle.solver import solve_exhaustive_reference


def lots(*pairs):
    return [ListingLot(UUID(int=i + 1), stock, rate, 1) for i, (stock, rate) in enumerate(pairs)]


@given(
    st.lists(st.tuples(st.integers(1, 4), st.integers(1, 6)), max_size=5),
    st.integers(1, 20),
    st.one_of(st.none(), st.integers(0, 50)),
    st.booleans(),
)
@settings(max_examples=220, deadline=None)
def test_exhaustive_oracle(pairs, target, cap, multi):
    outcomes = []
    for counts in product(*(range(stock + 1) for stock, _ in pairs)):
        qty = sum(counts)
        cost = sum(n * pair[1] for n, pair in zip(counts, pairs, strict=True))
        legs = sum(n > 0 for n in counts)
        if qty <= target and (cap is None or cost <= cap) and (multi or legs <= 1):
            outcomes.append((-qty, cost, legs))
    data = lots(*pairs)
    actual = allocate(target, cap, multi, data)
    assert (-actual["qty_kg"], actual["total_paise"], len(actual["selected"])) == min(outcomes)
    assert actual == allocate(target, cap, multi, data[::-1])
    assert actual["shortage_kg"] == actual["supply_gap_kg"] + actual["budget_gap_kg"]


@pytest.mark.parametrize("cap,multi", [(0, True), (9, True), (9, False), (None, True), (None, False)])
def test_allocation_matches_independent_handover_oracle(cap, multi):
    data = lots((3, 2), (4, 3), (2, 3))
    reference = solve_exhaustive_reference(
        [ExecutableLot(str(lot.listing_id), str(lot.listing_id), lot.stock_kg, lot.rate_paise_per_kg) for lot in data],
        5,
        BudgetMode.UNLIMITED if cap is None else BudgetMode.CAPPED,
        cap,
        split_mode=SplitMode.MULTI_LOT if multi else SplitMode.SINGLE_LOT,
    )
    actual = allocate(5, cap, multi, data)
    assert (actual["qty_kg"], actual["total_paise"], len(actual["selected"]), actual["shortage_kg"]) == (
        reference.allocated_kg,
        reference.total_cost_paise,
        reference.lot_count,
        reference.shortfall_kg,
    )


def test_reference_recovery():
    a, b, c = lots((300, 2500), (200, 2600), (200, 2700))
    assert allocate(500, 1300000, True, [a, b, c])["total_paise"] == 1270000
    assert allocate(500, 1300000, True, [a, c])["total_paise"] == 1290000
    r = allocate(500, 1280000, True, [a, c])
    assert [s["qty_kg"] for s in r["selected"]] == [300, 196]
    assert (r["total_paise"], r["extra_budget_paise"], r["unused_budget_paise"]) == (1279200, 10000, 800)
    assert allocate(500, 0, True, [a, c])["qty_kg"] == 0
    r = allocate(500, 900000, True, lots((300, 2500), (100, 2700)))
    assert (r["qty_kg"], r["total_paise"], r["supply_gap_kg"], r["budget_gap_kg"]) == (355, 898500, 100, 45)
    assert r["extra_budget_paise"] is None


def test_single_lot_and_equal_price_and_source():
    assert allocate(8, None, False, lots((2, 1), (8, 9)))["total_paise"] == 72
    r = allocate(8, None, True, lots((4, 1), (8, 1), (8, 1)))
    assert len(r["selected"]) == 1 and r["selected"][0]["listing_id"] == UUID(int=2)
    with pytest.raises(Fault, match="MIXED_INVENTORY"):
        allocate(9, None, True, [*lots((8, 7)), QuoteLot(uuid4(), 1, 1, 1)])
    with pytest.raises(Fault, match="NARROW_SEARCH"):
        allocate(9, None, True, lots(*[(1, 1)] * 501))
    with pytest.raises(Fault, match="INVALID_BUDGET"):
        allocate(9, False, True, lots((9, 1)))


@pytest.mark.parametrize("bad", [True, "2500", 2500.0, -1, 10**12 + 1])
def test_strict_cap(bad):
    with pytest.raises(ValidationError):
        GoalInput(budget_mode="CAPPED", budget_paise=bad)


def test_unknown_compatibility_and_exclusions():
    now = datetime.now(UTC)
    goal = {
        "status": "ACTIVE",
        "allow_multiple": True,
        "commodity_id": uuid4(),
        "supplier_mode": "ANY",
        "variety_id": None,
        "grade_policy": {"mode": "EXACT", "grade": "A"},
        "locality_scope": {"mode": "ANY"},
        "pickup_mode": "BUYER_PICKUP",
        "needed_by": now.date() + timedelta(days=1),
    }
    listing = {
        "id": uuid4(),
        "seller_id": uuid4(),
        "commodity_id": goal["commodity_id"],
        "status": "PUBLISHED",
        "remaining_qty_kg": 9,
        "available_until": now + timedelta(days=2),
        "ready_on": now.date(),
        "locality_id": uuid4(),
        "divisible": True,
        "pickup_mode": "BUYER_PICKUP",
    }
    assert classify(goal, listing, now, set(), set()) == ("UNKNOWN", "GRADE")
    listing["declared_grade"] = "a"
    assert classify(goal, listing, now, set(), set())[0] == "COMPATIBLE"
    assert classify(goal, dict(listing, divisible=False), now, set(), set())[1] == "FIXED_PACK"
    assert classify(goal, dict(listing, available_until=now), now, set(), set())[1] == "UNAVAILABLE"
    assert classify(goal, dict(listing, pickup_mode="SELLER_DELIVERY"), now, set(), set())[1] == "PICKUP"
    assert classify(dict(goal, supplier_mode="ONLY"), listing, now, set(), set())[1] == "SUPPLIER_SCOPE"
    assert (
        classify(dict(goal, supplier_mode="EXCLUDE"), listing, now, {listing["seller_id"]}, set())[1]
        == "SUPPLIER_SCOPE"
    )


def test_compare_unknown_expense_negative_proceeds_and_extra_cost():
    actor = Principal(uuid4(), "SELLER", uuid4())
    assert compare(actor, "seller", Comparison(qty_kg=1, rate_paise_per_kg=100))["net_paise"] is None
    assert (
        compare(actor, "seller", Comparison(qty_kg=1, rate_paise_per_kg=100, expenses_paise=150))["net_paise"]
        == -50
    )
    r = compare(
        Principal(uuid4(), "BUYER", uuid4()),
        "buyer",
        Comparison(
            qty_kg=500,
            rate_paise_per_kg=2500,
            expenses_paise=150000,
            alternative_rate_paise_per_kg=2700,
            alternative_expenses_paise=30000,
        ),
    )
    assert r["difference_paise"] == 100000 and r["adjusted_difference_paise"] == -20000


def test_commercial_totals_preserve_zero_and_enforce_limit():
    assert goods_total(39, 933) == 36_387
    assert goods_total(1_000_000, 1_000_000) == MAX_MONEY_PAISE
    with pytest.raises(Fault, match="INVALID_QUANTITY"):
        goods_total(True, 933)
    buyer = Principal(uuid4(), "BUYER", uuid4())
    base = Comparison(qty_kg=1_000_000, rate_paise_per_kg=1_000_000)
    assert compare(buyer, "buyer", base)["expenditure_paise"] is None
    assert compare(buyer, "buyer", base.model_copy(update={"expenses_paise": 0}))["expenditure_paise"] == MAX_MONEY_PAISE
    with pytest.raises(Fault, match="AMOUNT_LIMIT"):
        compare(buyer, "buyer", base.model_copy(update={"expenses_paise": 1}))


def test_collection_bounds_are_ist_and_expiry_is_exclusive():
    from datetime import date, datetime, timedelta, timezone
    from commerce.collection import window, compatible

    now = datetime(2031, 1, 1, 18, 30, tzinfo=timezone.utc)
    today = date(2031, 1, 2)
    earlier = today - timedelta(days=1)
    tomorrow = today + timedelta(days=1)
    later = tomorrow + timedelta(days=5)
    midnight = now + timedelta(days=1)
    assert window(earlier, midnight, now, later) == (today, today)
    assert window(earlier, midnight, now, earlier) is None
    assert window(tomorrow, midnight, now, later) is None
    assert window(tomorrow, midnight + timedelta(microseconds=1), now, later) == (tomorrow, tomorrow)
    assert window(earlier, midnight, midnight, later) is None
    assert window(earlier, midnight + timedelta(days=4), now, today) == (today, today)
    assert compatible("BOTH", "SELLER_DELIVERY")
    assert not compatible("BUYER_PICKUP", "SELLER_DELIVERY")
