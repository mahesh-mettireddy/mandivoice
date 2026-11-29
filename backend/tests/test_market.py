"""Market tests use a local mock HTTP transport (test fixtures live only here, R-ZMD-01.2)."""
from datetime import date, datetime, timezone

import httpx
import pytest

from app import clock
from app.domain import market as dm
from app.domain.resolve import metro_districts, resolve_commodity, resolve_place
from app.domain.units import DomainError
from app.providers.market import DharunProvider
from app.services.market import MarketService


def _row(market, price, district="Hyderabad", d="2026-11-29", state="Telangana", variety="Deshi"):
    return {"date": d, "state": state, "district": district, "market": market, "commodity": "Tomato", "variety": variety,
            "grade": "Local", "min_price": price, "max_price": price, "modal_price": price}


def _svc(rows, status=200, counter=None):
    def handler(request):
        if counter is not None:
            counter.append(1)
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json={"data": rows, "meta": {"source": {"version": "v1", "retrieved": "x"}}})
    return MarketService(DharunProvider(client=httpx.Client(transport=httpx.MockTransport(handler))))


def test_quintal_to_kg_exact_and_recommendation(conn):
    clock.set_fixed(datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc))
    rows = [_row("A", 1800), _row("B", 2000, district="Ranga Reddy"), _row("C", 2200, district="Medchal Malkajgiri")]
    r = _svc(rows).get_prices(conn, commodity="Tomato", state="Telangana", district="Hyderabad")
    assert r["stats"]["n_markets"] == 3 and r["stats"]["geography_used"] == "metro area"
    assert r["stats"]["median_paise_per_kg"] == 2000  # 2000 rupees/quintal = 20.00 rupees/kg = 2000 paise
    assert r["freshness"] == "today" and r["provenance"]["origin"] == "live"


def test_fewer_than_three_markets_gives_no_suggestion(conn):
    clock.set_fixed(datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc))
    r = _svc([_row("A", 1800), _row("B", 1900)]).get_prices(conn, commodity="Tomato", state="Telangana", district="Hyderabad")
    assert r["stats"]["suggested_ask_paise_per_kg"] is None


def test_identical_prices_flagged(conn):
    clock.set_fixed(datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc))
    r = _svc([_row("A", 1800), _row("B", 1800), _row("C", 1800)]).get_prices(conn, commodity="Tomato", state="Telangana", district="Hyderabad")
    assert r["stats"]["identical_prices"] is True


def test_provider_failure_uses_cache_then_unavailable(conn):
    clock.set_fixed(datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc))
    _svc([_row("A", 1800), _row("B", 1900), _row("C", 2000)]).get_prices(conn, commodity="Tomato", state="Telangana")
    clock.set_fixed(datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc))  # next day, beyond 30 min cache
    r = _svc([], status=503).get_prices(conn, commodity="Tomato", state="Telangana")
    assert r["freshness"] == "recent"  # not "today": never call old prices current (R-DATA-03.2)
    assert any("failed" in t["result"] for t in r["providers_tried"])
    with pytest.raises(DomainError) as e:
        _svc([], status=503).get_prices(conn, commodity="Onion", state="Telangana")
    assert e.value.code == "DATA_UNAVAILABLE"


def test_cache_within_30_minutes_avoids_second_call(conn):
    clock.set_fixed(datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc))
    calls: list[int] = []
    s = _svc([_row("A", 1800)], counter=calls)
    s.get_prices(conn, commodity="Tomato", state="Telangana")
    s.get_prices(conn, commodity="Tomato", state="Telangana")
    assert len(calls) == 1


def test_invalid_rows_dropped():
    assert dm.normalize_record({"date": "bad", "state": "x", "market": "m", "commodity": "c", "modal_price": 5}, origin="live", source_version=None, retrieved_at="") is None
    assert dm.normalize_record({"date": "2026-11-29", "state": "x", "market": "m", "commodity": "c", "modal_price": -1}, origin="live", source_version=None, retrieved_at="") is None


def test_freshness_classes():
    t = date(2026, 11, 29)
    assert dm.freshness(t, t) == "today"
    assert dm.freshness(date(2026, 11, 27), t) == "recent"
    assert dm.freshness(date(2026, 11, 20), t) == "historical"


@pytest.mark.parametrize("text,expected", [
    ("tomato price in hyderabad", "Tomato"), ("టమాటా ధర ఎంత", "Tomato"), ("टमाटर का भाव", "Tomato"),
    ("500 kilos of onions", "Onion"), ("ఉల్లిపాయలు", "Onion"), ("green banana rate", "Banana - Green"), ("tomatto", "Tomato"),
])
def test_resolve_commodity(text, expected):
    assert resolve_commodity(text)[0]["name"] == expected


def test_resolve_place_all_scripts():
    assert resolve_place("near Hyderabad")["district"] == "Hyderabad"
    assert resolve_place("హైదరాబాద్ దగ్గర")["district"] == "Hyderabad"
    assert resolve_place("हैदराबाद में")["state"] == "Telangana"
    assert resolve_place("somewhere unknown")["state"] is None
    assert "Ranga Reddy" in metro_districts("Telangana", "Hyderabad")
