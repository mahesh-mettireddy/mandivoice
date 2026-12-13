"""Gate G01, synthetic accounts on PostgreSQL with per-test transaction rollback."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection

from adapters import access, identity_http
from adapters.identity_cli import import_directory
from adapters.identity_store import ArgonPasswords, Directory, Users, consume
from bootstrap import app as bootstrap
from identity.contracts import Place
from shared.core import Fault

PIN = "999999"
PLACE = {
    "pin": PIN,
    "office_name": "Fictional Ward",
    "state": "Synthetic State",
    "district": "Example District",
}


def account(**changes: Any) -> dict[str, Any]:
    return {
        "username": "gate1_" + uuid4().hex,
        "password": token_urlsafe(16),
        "role": "SELLER",
        "language": "te",
        "display_name": "రైతు",
        "declared_locality": dict(PLACE, confirmed=True),
        **changes,
    }


@pytest.fixture()
def context(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, access.Sql]]:
    # Real schema, locks and SQL. Map request boundaries to savepoints so no fictional
    # profiles are left behind in a shared developer database.
    with access.engine.connect() as conn:
        tx = conn.begin()

        class Transaction:
            @contextmanager
            def begin(self) -> Iterator[Connection]:
                with conn.begin_nested():
                    yield conn

        test_engine = Transaction()
        monkeypatch.setattr(access, "engine", test_engine)
        monkeypatch.setattr(identity_http, "engine", test_engine)
        monkeypatch.setenv("COOKIE_SECURE", "1")
        monkeypatch.setattr(bootstrap, "engine", test_engine)
        monkeypatch.setattr(bootstrap, "public", "https://testserver")
        client = TestClient(
            bootstrap.app,
            base_url="https://testserver/api/v1/",
            headers={"Origin": "https://testserver"},
            client=(uuid4().hex, 50000),
        )
        try:
            yield client, access.Sql(conn)
        finally:
            client.close()
            tx.rollback()


Context = tuple[TestClient, access.Sql]


def test_minimal_health_with_optional_services_off(context: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _ = context
    monkeypatch.delenv("DISPOSABLE_DATABASE", raising=False)
    assert c.get("health/live").json() == {"service": "mandivoice", "status": "ok"}
    assert c.get("health/ready").status_code == 401
    assert c.get("admin/stats").status_code == 401
    assert c.post("auth/register", json=account()).status_code == 200
    assert c.get("health/ready").json() == {"status": "ready"}


def test_registration_strict_role_and_declared_place(context: Context) -> None:
    c, u = context
    assert c.get("me").status_code == 401
    assert c.get("localities", params={"pin": PIN}).status_code == 401
    for payload in [
        account(role="ADMIN"),
        account(user_id=str(uuid4())),
        account(username="admin"),
        account(declared_locality=PLACE),
        account(declared_locality=dict(PLACE, confirmed=False)),
        account(declared_locality=dict(PLACE, confirmed=1)),
        account(declared_locality=None),
        account(declared_locality=None, locality_id=str(uuid4())),
        account(language="other"),
    ]:
        assert c.post("auth/register", json=payload).status_code == 422
    assert c.post("auth/register/localities", json={"pin": 123456}).status_code == 422
    data = account()
    r = c.post("auth/register", json=data)
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "SELLER"
    assert r.json()["locality"]["source_version"] == "USER_DECLARED"
    assert c.get("localities", params={"pin": PIN}).json()["items"] == []
    assert c.post("auth/register/localities", json={"pin": PIN}).json()["items"] == []
    assert (
        c.post(
            "auth/register", json=account(declared_locality=None, locality_id=r.json()["locality_id"])
        ).status_code
        == 422
    )
    assert c.post("auth/register", json={**data, "username": data["username"].upper()}).status_code == 409
    assert c.get("me").json() == r.json()
    assert "password" not in r.text and "session" not in r.text
    assert all(flag in r.headers["set-cookie"] for flag in ("HttpOnly", "Secure", "SameSite=lax"))
    row = u.one(
        "SELECT token_hash,csrf_hash,password_hash FROM sessions JOIN users ON users.id=sessions.user_id WHERE username=:name",
        name=data["username"],
    )
    assert row and row["password_hash"].startswith("$argon2id$")
    assert row["token_hash"] != c.cookies["mv_session"] and row["csrf_hash"] != r.json()["csrf"]


def test_directory_requires_explicit_choice(context: Context) -> None:
    c, u = context
    directory = Directory(u)
    ids = [
        directory.record(Place(**dict(PLACE, office_name=office)), "SYNTHETIC_FIXTURE")
        for office in ["Office A", "Office B"]
    ]
    found = c.post("auth/register/localities", json={"pin": PIN}).json()["items"]
    assert {str(i) for i in ids} == {p["id"] for p in found}
    assert c.post("auth/register", json=account()).status_code == 422
    r = c.post("auth/register", json=account(declared_locality=None, locality_id=str(ids[1])))
    assert r.json()["locality"]["office_name"] == "Office B"


def test_account_switch_and_csrf(context: Context) -> None:
    c, u = context
    a = account()
    first = c.post("auth/register", json=a).json()
    old = c.cookies["mv_session"]
    second = c.post("auth/register", json=account(role="BUYER")).json()
    assert c.get("me").json() == second
    with pytest.raises(Fault):
        identity_http.authenticate(u, old)
    assert c.post("auth/logout", headers={"X-CSRF-Token": first["csrf"]}).status_code == 403
    assert c.post("auth/logout").status_code == 403
    response = c.post("auth/login", json={"username": a["username"], "password": a["password"]})
    assert response.json()["id"] == first["id"] and response.json()["csrf"] != first["csrf"]
    token = c.cookies["mv_session"]
    assert c.post("auth/logout", headers={"X-CSRF-Token": response.json()["csrf"]}).status_code == 200
    assert c.get("me").status_code == 401
    with pytest.raises(Fault):
        identity_http.authenticate(u, token)


def test_expired_or_disabled_session(context: Context) -> None:
    c, u = context
    data = account()
    r = c.post("auth/register", json=data)
    uid = r.json()["id"]
    u.run("UPDATE sessions SET expires_at=clock_timestamp()-interval '1 second' WHERE user_id=:uid", uid=uid)
    assert c.get("me").status_code == 401
    credentials = {k: data[k] for k in ["username", "password"]}
    assert c.post("auth/login", json=credentials).status_code == 200
    u.run("UPDATE users SET enabled=false WHERE id=:uid", uid=uid)
    assert c.get("me").status_code == 401
    assert c.post("auth/login", json=credentials).status_code == 401


def test_patch_no_cross_user_or_role_elevation(context: Context) -> None:
    c, _u = context
    me = c.post("auth/register", json=account()).json()

    def patch(version: int, **fields: Any) -> Any:
        return c.patch(
            "me/preferences",
            json={"expected_version": version, "patch": fields},
            headers={"X-CSRF-Token": me["csrf"]},
        )

    invalid: list[dict[str, Any]] = [
        {"role": "ADMIN"},
        {"user_id": str(uuid4())},
        {"locality_id": None},
        {"display_name": None},
        {"language": None},
        {},
    ]
    for fields in invalid:
        assert patch(1, **fields).status_code == 422
    updated = patch(1, business_name="Fictional Farms", language="hi", commodities=["चावल"])
    assert updated.json()["version"] == 2
    assert patch(1, display_name="Other").status_code == 409
    cleared = patch(2, business_name=None).json()
    assert cleared["preferences"] == {"commodities": ["चावल"]}
    assert cleared["language"] == "hi"
    assert c.post("auth/register", json=account()).json()["preferences"] == {}


def test_failed_attempts_and_admin_login(context: Context) -> None:
    c, u = context
    name = "owner_" + uuid4().hex
    secret = token_urlsafe(16)
    loc = Directory(u).record(Place(**PLACE), "SYNTHETIC_FIXTURE")
    Users(u).seed_admin(name, ArgonPasswords().hash(secret), loc)
    wrong = {"username": name, "password": token_urlsafe(20)}
    assert c.post("auth/login", json=wrong).status_code == 401
    assert c.post("auth/login", json={**wrong, "password": secret}).json()["role"] == "ADMIN"
    for _ in range(15):
        assert consume(u, "login-name", name, 15)
    assert c.post("auth/login", json=wrong).status_code == 429


def test_cross_origin_and_untrusted_input(context: Context) -> None:
    c, _ = context
    data = account()
    assert c.post("auth/register", json=data, headers={"Origin": "https://different.test"}).status_code == 403
    private_canary = token_urlsafe(16)
    invalid = c.post("auth/register", json={**data, private_canary: private_canary})
    assert invalid.status_code == 422
    assert data["password"] not in invalid.text and private_canary not in invalid.text


def test_load_directory_strict_checksum_and_repeat(context: Context, tmp_path: Path) -> None:
    c, u = context
    path = tmp_path / "places.csv"
    path.write_text("pin,office_name,district,state\n999999,Fictional Office,Sample District,Example State\n")
    with pytest.raises(Fault):
        import_directory(u, path, "SYNTHETIC", "wrong")
    with pytest.raises(Fault):
        import_directory(u, path, "USER_DECLARED", sha256(path.read_bytes()).hexdigest())
    for _ in range(2):
        assert import_directory(u, path, "SYNTHETIC", sha256(path.read_bytes()).hexdigest()) == 1
    result = c.post("auth/register/localities", json={"pin": PIN}).json()
    assert [x["office_name"] for x in result["items"]] == ["Fictional Office"]


def test_hosted_cookies_cannot_be_downgraded(context: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _ = context
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    r = c.post("auth/register", json=account())
    assert "Secure" in r.headers["set-cookie"]
    logged_out = c.post("auth/logout", headers={"X-CSRF-Token": r.json()["csrf"]})
    assert "Secure" in logged_out.headers["set-cookie"]


def test_pin_correction_and_preference_clearing(context: Context) -> None:
    c, _u = context
    data = account()
    me = c.post("auth/register", json=data).json()
    headers = {"X-CSRF-Token": me["csrf"]}
    update = {
        "expected_version": 1,
        "patch": {
            "declared_locality": dict(PLACE, confirmed=True, office_name="Alternate office"),
            "communication_style": "Compact",
            "commodities": ["బియ్యం"],
        },
    }
    edited = c.patch("me/preferences", json=update, headers=headers)
    assert edited.json()["locality"]["office_name"] == "Alternate office"
    assert edited.json()["locality_id"] != me["locality_id"]
    assert c.get("localities", params={"pin": PIN}).json()["items"] == []
    saved = c.patch(
        "me/preferences",
        json={"expected_version": 2, "patch": {"communication_style": None, "commodities": None}},
        headers=headers,
    )
    assert saved.json()["preferences"] == {}
    assert saved.json()["locality_id"] == edited.json()["locality_id"]
    canary = token_urlsafe(12)
    for attempt in (
        {"language": None},
        {"commodities": [canary, canary]},
        {"business_name": canary + "\u202e"},
    ):
        r = c.patch("me/preferences", json={"expected_version": 3, "patch": attempt}, headers=headers)
        assert r.status_code == 422 and canary not in r.text
    assert c.get("me").json() == saved.json()


def test_http_origin_and_loopback_cookie(context: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    _, _db = context
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    monkeypatch.setattr(bootstrap, "public", "")
    payload = account()
    origin = "http://127.0.0.1:8010"
    with closing(TestClient(bootstrap.app, base_url=origin, client=("127.0.0.1", 50001))) as local:
        path = "/api/v1/auth/register"
        assert local.post(path, json=payload).status_code == 403
        assert local.post(path, json=payload, headers={"Origin": "http://localhost:8010"}).status_code == 403
        response = local.post(path, json=payload, headers={"Origin": origin})
        assert response.status_code == 200
        assert "Secure" not in response.headers["set-cookie"]
        assert "HttpOnly" in response.headers["set-cookie"]
        assert local.get("/api/v1/me").json()["username"] == payload["username"]
    with closing(TestClient(bootstrap.app, base_url=origin, client=("192.0.2.10", 50001))) as bridged:
        response = bridged.post(path, json=account(), headers={"Origin": origin})
        assert response.status_code == 200
        assert "Secure" in response.headers["set-cookie"]
    with closing(
        TestClient(bootstrap.app, base_url="http://192.0.2.10:8010", client=("192.0.2.10", 50001))
    ) as lan:
        assert lan.get("/api/v1/health/live").status_code == 403


def test_admin_operations_private_paging_and_provider_counts(context: Context) -> None:
    c,u=context
    name="owner_"+uuid4().hex
    secret=token_urlsafe(18)
    loc=Directory(u).record(Place(**PLACE),"SYNTHETIC_FIXTURE")
    Users(u).seed_admin(name,ArgonPasswords().hash(secret),loc)
    assert c.post("auth/login", json={"username":name,"password":secret}).json()["role"]=="ADMIN"
    for status in (200,502):
        u.run("""INSERT INTO request_metrics(request_id,route_kind,status,duration_ms,provider,fallback_count)
                 VALUES (:rid,'/test',:status,20,:name,:retries)""",
              rid=uuid4(),status=status,name=name,retries=int(status==200))
    rows=c.get("admin/providers").json()["items"]
    metric=next(r for r in rows if r["provider"]==name)
    assert (metric["requests"],metric["failures"],metric["fallbacks"])==(2,1,1)
    assert metric["tokens_in"] is None
    stats=c.get("admin/stats").json()
    assert "wishu_requests" in stats and "failure_percent" in stats
    first=c.get("admin/requests?limit=1").json()
    second=c.get("admin/requests",params={"limit":1,"cursor":first["next_cursor"]}).json()
    assert first["items"][0]["id"]!=second["items"][0]["id"]
    assert set(first["items"][0])=={"id","request_id","route_kind","created_at","status","duration_ms"}
    assert c.get("seller/earnings").status_code==403
    assert c.get("history/timeline").status_code==403


def test_commit_failure_precedes_success_response(context: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    c,u=context
    who=c.post("auth/register",json=account(role="SELLER")).json()
    def failing_commit():
        with u.savepoint():
            yield u
            raise SQLAlchemyError("private transaction failure fixture")

    monkeypatch.setitem(bootstrap.app.dependency_overrides,access.database,failing_commit)
    response=c.post("seller/drafts",json={"qty_kg":33},headers={
        "X-CSRF-Token":who["csrf"],"Idempotency-Key":uuid4().hex})
    assert response.status_code==503
    assert "private transaction" not in response.text
    assert u.one("SELECT count(*) n FROM produce_drafts WHERE seller_id=:uid",uid=who["user_id"])=={"n":0}


def test_trusted_proxy_rate_limit_and_spoof_resistance(context: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    _, u = context
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("COOKIE_SECURE", "0")
    origin = "https://testserver"
    untrusted_peer = "198.51.100.77"
    proxy_peer = "10.20.30.40"
    real_client = "203.0.113.42"
    spoofed_client = "198.51.100.99"

    # Untrusted peer cannot spoof X-Forwarded-For even when TRUSTED_PROXY_IPS is set (or empty).
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    for _ in range(59):
        assert consume(u, "register", untrusted_peer, 60)
    with closing(TestClient(bootstrap.app, base_url=origin, client=(untrusted_peer, 50001), headers={"Origin": origin})) as raw:
        assert raw.post("/api/v1/auth/register", json=account(), headers={"X-Forwarded-For": spoofed_client}).status_code == 200
        assert raw.post("/api/v1/auth/register", json=account(), headers={"X-Forwarded-For": real_client}).status_code == 429

    # Configured trusted proxy extracts right-most non-trusted hop; spoofed leftmost hops and X-Forwarded-Host stay rejected.
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8, 172.16.0.1")
    with closing(TestClient(bootstrap.app, base_url=origin, client=(untrusted_peer, 50002), headers={"Origin": origin})) as not_proxy:
        assert not_proxy.post("/api/v1/auth/register", json=account(), headers={"X-Forwarded-For": "203.0.113.5"}).status_code == 429
    with closing(TestClient(bootstrap.app, base_url=origin, client=(proxy_peer, 50003), headers={"Origin": origin})) as proxied:
        for _ in range(59):
            assert consume(u, "register", real_client, 60)
        assert proxied.post(
            "/api/v1/auth/register",
            json=account(),
            headers={"X-Forwarded-For": f"{spoofed_client}, {real_client}, 172.16.0.1"},
        ).status_code == 200
        assert proxied.post(
            "/api/v1/auth/register",
            json=account(),
            headers={"X-Forwarded-For": f"198.51.100.123, {real_client}, 10.1.2.3"},
        ).status_code == 429
        # Unrelated client behind the same trusted proxy is not blocked by real_client's bucket.
        assert proxied.post(
            "/api/v1/auth/register",
            json=account(),
            headers={"X-Forwarded-For": "203.0.113.88, 10.1.2.3"},
        ).status_code == 200
        # Proxy headers never weaken Host/Origin checks or local-loopback cookie rules.
        assert proxied.get("/api/v1/health/live", headers={"Host": "evil.example", "X-Forwarded-Host": "testserver"}).status_code == 403
        local_origin = "http://127.0.0.1:8010"
        monkeypatch.setattr(bootstrap, "public", "")
        with closing(TestClient(bootstrap.app, base_url=local_origin, client=(proxy_peer, 50004))) as remote_proxy:
            resp = remote_proxy.post(
                "/api/v1/auth/register",
                json=account(),
                headers={"Origin": local_origin, "X-Forwarded-For": "127.0.0.1"},
            )
            assert resp.status_code == 200 and "Secure" in resp.headers["set-cookie"]
