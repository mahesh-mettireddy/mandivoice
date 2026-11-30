import httpx
import pytest
from fastapi.testclient import TestClient

from app import clock
from app import db as dbm
from app.config import settings
from app.services.ratelimit import limiter


@pytest.fixture()
def conn(tmp_path):
    settings.data_dir = tmp_path
    settings.models_dir = tmp_path / "models"  # no models in tests: nothing heavy is loaded
    c = dbm.connect(tmp_path / "app.db")
    dbm.migrate(c)
    yield c
    c.close()
    clock.set_fixed(None)


def _mock_provider():
    rows = [{"date": clock.today_ist().isoformat(), "state": "Telangana", "district": d, "market": f"M{i}", "commodity": "Tomato",
             "variety": "Local", "grade": "A", "min_price": 1800 + i * 100, "max_price": 2000 + i * 100, "modal_price": 1900 + i * 100}
            for i, d in enumerate(["Hyderabad", "Ranga Reddy", "Medchal Malkajgiri", "Hyderabad"])]
    return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": rows, "meta": {"source": {"version": "t", "retrieved": "x"}}})))


@pytest.fixture()
def client(tmp_path):
    settings.data_dir = tmp_path
    settings.models_dir = tmp_path / "models"
    settings.static_dir = tmp_path / "nostatic"
    limiter.reset()
    from app.api import app as appmod
    from app.providers.market import DharunProvider
    from app.tools.market_tools import market_service
    market_service.provider = DharunProvider(client=_mock_provider())
    with TestClient(appmod.app, base_url="http://localhost") as c:
        yield c
    clock.set_fixed(None)


class User:
    """A separate browser: its own cookie jar and CSRF token."""
    def __init__(self, app, handle, lang="en", district="Hyderabad"):
        self.c = TestClient(app, base_url="http://localhost")
        r = self.c.post("/api/auth/register", json={"handle": handle, "display_name": handle.title(), "password": "a long password 1", "language": lang,
                                                    "state": "Telangana", "district": district})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["csrf"]
        self.id = r.json()["user"]["id"]

    def post(self, path, json=None, **kw):
        return self.c.post(path, json=json, headers={"X-CSRF-Token": self.csrf}, **kw)

    def patch(self, path, json=None):
        return self.c.patch(path, json=json, headers={"X-CSRF-Token": self.csrf})

    def get(self, path, **kw):
        return self.c.get(path, **kw)

    def approve(self, card, **extra):
        d = card["data"]
        r = self.post(f"/api/approvals/{d['pending_id']}/decision", {"decision": "approve", "args_hash": d["args_hash"], **extra})
        return r


@pytest.fixture()
def users(client):
    from app.api import app as appmod
    return User(appmod.app, "seller_a", "te"), User(appmod.app, "buyer_b", "hi")