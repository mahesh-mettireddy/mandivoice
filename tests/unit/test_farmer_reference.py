"""G03/G04 deterministic observation and draft policy tests. All records are synthetic."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from adapters.farmer_data import parse
from commerce.supply import DraftFields
from market.reference import paise_per_kg, summarize

TODAY = date(2026, 12, 12)


def item(market="A", scope="DISTRICT", days=1, price=2200, variety="Red", grade="A"):
    return {
        "market": market,
        "scope": scope,
        "observed_on": TODAY - timedelta(days=days),
        "modal_paise_per_kg": price,
        "variety": variety,
        "grade": grade,
        "district": "D",
        "source": "test",
        "source_record_key": market,
    }


def test_temporal_and_geographic_priority():
    rows = [item(scope="LOCAL", days=4), item("B", scope="STATE", days=0), item("C", days=3)]
    result = summarize(rows, TODAY, 3, 30)
    assert result["kind"] == "RECENT_CACHED"
    assert result["prices"] == [rows[2]]
    assert summarize(rows, TODAY, 0, 30)["prices"] == [rows[1]]
    assert summarize(rows, TODAY, 3, 30, frozenset(["C"]))["kind"] == "LIVE"


def test_history_boundaries_and_future_reports():
    result = summarize([item(days=30)], TODAY, 3, 30)
    assert (result["kind"], result["age_days"]) == ("HISTORICAL", 30)
    assert summarize([item(days=-1), item(days=31)], TODAY, 3, 30)["kind"] == "UNAVAILABLE"


def test_comparable_distinct_markets_required_for_median():
    rows = [item("A"), item("B", price=2100), item("C", price=2400)]
    assert summarize(rows, TODAY, 3, 30)["median_paise_per_kg"] == 2200
    assert summarize(rows[:2] * 2, TODAY, 3, 30)["median_paise_per_kg"] is None
    assert summarize([*rows, item("D", grade="B")], TODAY, 3, 30)["median_paise_per_kg"] is None
    assert summarize([*rows, item("D", variety="Pink")], TODAY, 3, 30)["median_paise_per_kg"] is None


def test_prices_and_validation():
    assert paise_per_kg(Decimal("1234.5")) == 1235
    row = {
        "date": "2026-12-11",
        "state": "S",
        "district": "D",
        "market": "M",
        "commodity": "C",
        "min_price": "1234.4",
        "modal_price": 2001,
        "max_price": 3333,
    }
    stamp = datetime(2026, 12, 12, tzinfo=UTC)
    obs = parse(row, stamp)
    assert obs["low"] == 1234 and obs["rmin"] == "1234.4"
    assert parse({**row, "modal_price": 2002}, stamp)["record_key"] == obs["record_key"]
    assert parse({**row, "unit": "INR/quintal"}, stamp) == obs
    for change in [
        {"date": "2027-01-01"},
        {"min_price": 2002},
        {"max_price": 0},
        {"modal_price": "NaN"},
        {"unit": "INR/kg"},
        {"original_unit": "USD/quintal"},
        {"unit": None},
    ]:
        with pytest.raises(ValueError):
            parse({**row, **change}, stamp)


@pytest.mark.parametrize("value", [0, -1, True, 1.2, "5", 1000001])
def test_executable_fields_strict(value):
    for field in ("qty_kg", "ask_rate_paise_per_kg"):
        with pytest.raises(ValidationError):
            DraftFields.model_validate({field: value})
