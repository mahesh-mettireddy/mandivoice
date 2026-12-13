"""G03/G04 deterministic observation and draft policy tests. All records are synthetic."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from adapters.farmer_data import OFFICIAL, AgmarknetOfficial, parse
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


def test_summary_does_not_borrow_older_markets_to_reach_minimum():
    rows = [item("A"), item("B"), item("C", days=2)]
    result = summarize(rows, TODAY, 3, 30)
    assert result["median_paise_per_kg"] is None
    assert result["sample_count"] == 2
    assert result["prices"] == rows[:2]


@pytest.mark.asyncio
async def test_official_state_and_date_contract(monkeypatch, caplog):
    def respond(request):
        assert str(request.url).split("?")[0] == OFFICIAL
        assert request.url.params["filters[state.keyword]"] == "Telangana"
        assert request.url.params["filters[commodity]"] == "Tomato"
        row = {"state":"Telangana", "commodity":"Tomato", "arrival_date":"09/12/2026"}
        return httpx.Response(200, json={"records":[row,{**row,"state":"Kerala"},{**row,"arrival_date":"bad"}]})

    caplog.set_level("INFO", logger="httpx")
    monkeypatch.setenv("AGMARKNET_API_KEY", "private-market-canary")
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(**kw, transport=httpx.MockTransport(respond)))
    result = await AgmarknetOfficial().fetch("Tomato", "Telangana")
    assert [row["date"] for row in result] == ["2026-12-09"]
    assert "private-market-canary" not in caplog.text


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
