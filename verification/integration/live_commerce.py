"""C1 commercial driver bindings. Only HTTP creates business data, PostgreSQL observes it."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from typing import Any
from uuid import uuid4

from . import comp_assertions as check
from .api_client import ApiResponse, UserSessionClient
from .c1_commercial_driver import C1CommercialDriver
from .config import BlockedExternalDependency
from .pg_harness import run_barrier_threads

Row = dict[str, Any]


def expect(condition: bool, reason: str) -> None:
    if not condition:
        raise check.CommercialInvariantViolation(reason)


def race(*calls):
    workers = run_barrier_threads(calls, raise_on_unfinished=True)
    expect(all(w["ok"] for w in workers), "A concurrent request did not complete")
    return [w["result"] for w in workers]


def successful(res: ApiResponse) -> Row:
    expect(
        res.status == 200 and isinstance(res.json_data, dict),
        f"Expected successful object, HTTP {res.status}",
    )
    return res.json_data


def register(client: UserSessionClient, role: str, *, login=None) -> ApiResponse:
    return client.request(
        "POST",
        "/api/v1/auth/register",
        json_body={
            **(
                login
                or {"username": "mvcase_" + uuid4().hex, "password": token_urlsafe(24)}
            ),
            "role": role,
            "display_name": "Acceptance fixture",
            "language": "en",
            "declared_locality": {
                "pin": "999999",
                "office_name": "Acceptance ward",
                "district": "Test",
                "state": "Synthetic",
                "confirmed": True,
            },
        },
    )


class Trade:
    def __init__(self, driver: C1CommercialDriver, *, seller_login=None):
        self.driver = driver
        config = driver.config
        config.require_mutation_allowed()
        if not config.pg_dsn or not config.expected_revision:
            raise BlockedExternalDependency(
                "EXACT_TARGET",
                "A disposable psycopg DSN and exact revision are required",
            )
        self.dsn = config.pg_dsn.replace("postgresql+psycopg://", "postgresql://", 1)
        isolated(self)
        driver.verify_prerequisites()
        self.codes: list[int] = []
        self.seller = UserSessionClient(config)
        self.buyer = UserSessionClient(config)
        self.s = successful(register(self.seller, "SELLER", login=seller_login))
        self.b = successful(register(self.buyer, "BUYER"))
        # Prove that this exact API and database share both fresh identities.
        expect(
            self.one(
                "SELECT count(*) AS n FROM users WHERE id IN (%s,%s)",
                self.s["user_id"],
                self.b["user_id"],
            )["n"]
            == 2,
            "API and PG targets differ",
        )
        self.crop = self.read(self.seller, "/commodities?query=tomato")["items"][0][
            "id"
        ]
        self.ready = datetime.now(timezone.utc) + timedelta(days=2)
        self.pickup = self.ready.date().isoformat()
        self.lot = self.publish()
        self.before = self.stock(self.lot)

    def connect(self):
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(
            self.dsn,
            connect_timeout=5,
            row_factory=dict_row,
            options="-c lock_timeout=4000 -c statement_timeout=12000",
        )

    def one(self, sql, *args):
        with self.connect() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            row = conn.execute(sql, args).fetchone()
            expect(row is not None, "Scoped database observation missing")
            return row

    def read(self, actor, path):
        return successful(actor.request("GET", "/api/v1" + path))

    def send(self, actor, path, body, method="POST"):
        r = actor.request(
            method, "/api/v1" + path, json_body=body, idempotency_key=uuid4().hex
        )
        self.codes.append(r.status)
        return r

    def post(self, actor, path, body):
        return successful(self.send(actor, path, body))

    def decide(self, actor, view, key=None, decision="APPROVE"):
        r = actor.decide_proposal(
            view["id"],
            decision=decision,
            expected_hash=view["hash"],
            idempotency_key=key,
        )
        self.codes.append(r.status)
        return r

    def approve(self, actor, view):
        return successful(self.decide(actor, view))["recorded_action_outcome"]

    def lot_fields(self):
        return dict(
            commodity_id=self.crop,
            locality_id=self.s["locality_id"],
            ready_on=self.pickup,
            available_until=(self.ready + timedelta(days=2)).isoformat(),
            pickup_mode="BUYER_PICKUP",
            qty_kg=300,
            ask_rate_paise_per_kg=2500,
            divisible=True,
        )

    def publish(self, fields=None):
        draft = self.post(self.seller, "/seller/drafts", fields or self.lot_fields())
        view = self.post(
            self.seller,
            f"/seller/drafts/{draft['id']}/publication-review",
            {"expected_revision": draft["version"]},
        )
        return self.approve(self.seller, view)["listing_id"]

    def stock(self, lot):
        return self.one(
            """SELECT remaining_qty_kg AS kg,status,
                 (SELECT count(*) FROM agreements WHERE listing_id=l.id) AS agreements,
                 (SELECT coalesce(sum(qty_kg),0)::bigint FROM agreements WHERE listing_id=l.id) AS committed,
                 (SELECT count(*) FROM offers WHERE listing_id=l.id) AS offers
                 FROM listings l WHERE id=%s""",
            lot,
        )

    def goal(self, qty=300, cap=750000):
        return self.post(
            self.buyer,
            "/buyer/goals",
            dict(
                commodity_id=self.crop,
                qty_kg=qty,
                pickup_mode="BUYER_PICKUP",
                locality_scope={"mode": "ANY"},
                grade_policy={"mode": "ANY"},
                needed_by=self.pickup,
                allow_multiple=True,
                budget_mode="CAPPED",
                budget_paise=cap,
                supplier_mode="ONLY",
                supplier_ids=[self.s["user_id"]],
                status="ACTIVE",
            ),
        )

    def terms(self, lot=None):
        return dict(
            listing_id=lot or self.lot,
            qty_kg=300,
            rate_paise_per_kg=2500,
            pickup=self.pickup,
        )

    def standalone(self, actor=None):
        return self.post(
            actor or self.buyer,
            "/offers/standalone-review",
            dict(self.terms(), independent=True),
        )

    def linked(self, goal, lot=None, consent=None):
        data = dict(self.terms(lot), expected_revision=goal["revision"])
        if consent:
            data["consent_id"] = consent
        return self.post(self.buyer, f"/buyer/goals/{goal['id']}/offer-review", data)

    def grant(self, goal):
        view = self.post(
            self.buyer,
            f"/buyer/goals/{goal['id']}/partial-consent-review",
            dict(self.terms(), expected_revision=goal["revision"]),
        )
        return self.approve(self.buyer, view)["consent_id"]

    def approval(self, actor, oid):
        return self.post(
            actor, f"/offers/{oid}/approval-review", {"expected_version": 1}
        )

    def pending(self, view, actor=None):
        actor = actor or self.buyer
        oid = self.approve(actor, view)["offer_id"]
        first = self.approve(actor, self.approval(actor, oid))
        expect(first["status"] == "PENDING_OTHER_PARTY", "Unexpected first approval")
        return oid, self.approval(self.seller, oid)

    def state(self, oid):
        row = self.one(
            """SELECT state AS offer_state,current_terms_version AS version,
                (SELECT count(*) FROM agreements WHERE offer_id=o.id) AS agreement_count,
                (SELECT count(*) FROM offer_approvals WHERE offer_id=o.id) AS approval_count
                FROM offers o WHERE o.id=%s""",
            oid,
        )
        row["stock_unchanged"] = self.stock(self.lot)["kg"] == self.before["kg"]
        return row

    def result(self, name, expected, observed, **extra):
        expect(expected == observed, f"{name} differs from the required outcome")
        return {
            "observed_assertions": [
                {
                    "assertion_id": name,
                    "expected": expected,
                    "observed": observed,
                    "passed": expected == observed,
                }
            ],
            "before_state": self.before,
            "after_state": self.stock(self.lot),
            "http_outcomes": self.codes,
            "db_invariants": extra,
        }


def stock_race(driver):
    t = Trade(driver)
    second = UserSessionClient(driver.config)
    successful(register(second, "BUYER"))
    _, a = t.pending(t.standalone())
    _, b = t.pending(t.standalone(second), second)
    codes = sorted(
        r.status
        for r in race(lambda: t.decide(t.seller, a), lambda: t.decide(t.seller, b))
    )
    after = t.stock(t.lot)
    check.assert_comp_01_stock_race(
        t.before["kg"], after["kg"], after["committed"], after["agreements"], codes
    )
    return t.result(
        "one_winner",
        {"codes": [200, 409], "agreements": 1},
        {"codes": codes, "agreements": after["agreements"]},
    )


def cap_race(driver):
    t = Trade(driver)
    goal = t.goal()
    _, a = t.pending(t.linked(goal))
    _, b = t.pending(t.linked(goal, t.publish()))
    codes = sorted(
        r.status
        for r in race(lambda: t.decide(t.seller, a), lambda: t.decide(t.seller, b))
    )
    totals = t.one(
        """SELECT sum(qty_kg)::bigint AS kg,sum(total_paise)::bigint AS cost
                    FROM agreements WHERE goal_id=%s""",
        goal["id"],
    )
    check.assert_comp_02_goal_cap_race(
        goal["qty_kg"], goal["budget_paise"], totals["kg"], totals["cost"]
    )
    return t.result(
        "ledger",
        {"kg": 300, "cost": 750000, "codes": [200, 409]},
        dict(totals, codes=codes),
    )


def bilateral(driver):
    t = Trade(driver)
    oid, final = t.pending(t.standalone())
    first = t.state(oid)
    last = t.approve(t.seller, final)
    after = t.state(oid)
    receipts = [
        t.read(p, "/agreements/" + last["agreement_id"])["id"]
        for p in (t.buyer, t.seller)
    ]
    after["receipt_count"] = len(set(receipts))
    check.assert_comp_03_bilateral_approvals(first, after)
    # Repeat with concurrent approvals on a fresh lot in independent sessions.
    t.lot = t.publish()
    t.before = t.stock(t.lot)
    oid = t.approve(t.buyer, t.standalone())["offer_id"]
    a, b = t.approval(t.buyer, oid), t.approval(t.seller, oid)
    outcomes = race(lambda: t.approve(t.buyer, a), lambda: t.approve(t.seller, b))
    expect(
        sorted(x["status"] for x in outcomes) == ["COMMITTED", "PENDING_OTHER_PARTY"],
        "Concurrent approval mismatch",
    )
    return t.result(
        "concurrent_agreements",
        1,
        t.state(oid)["agreement_count"],
        first=first,
        second=after,
    )


def replay(driver):
    t = Trade(driver)
    key = uuid4().hex
    view = t.standalone()

    def send():
        return successful(t.decide(t.buyer, view, key))

    first, second = sorted(race(send, send), key=lambda x: x["replayed"])
    expect(
        not first["replayed"] and second["replayed"], "Concurrent replay was not unique"
    )
    writes = t.stock(t.lot)["offers"]
    again = send()
    conflict = t.decide(t.buyer, view, key, decision="REJECT")
    foreign = t.seller.action_status(key)
    expect(foreign.status == 404, "Other participant read private action key")
    for reply in (second, again):
        check.assert_comp_04_idempotency_replay(
            first,
            reply,
            conflict.status,
            foreign.status,
            writes,
            t.stock(t.lot)["offers"],
        )
    return t.result(
        "offers_after_replay",
        1,
        t.stock(t.lot)["offers"],
        foreign=foreign.status,
        conflict=conflict.status,
    )


def consent_race(driver):
    t = Trade(driver)
    goal = t.goal(500, 1280000)
    grant = t.grant(goal)
    a, b = (t.linked(goal, consent=grant) for _ in range(2))
    replies = race(lambda: t.decide(t.buyer, a), lambda: t.decide(t.buyer, b))
    expect(
        sorted(x.status for x in replies) == [200, 409],
        "Consent replay was not rejected",
    )
    oid = next(
        r.json_data["recorded_action_outcome"]["offer_id"]
        for r in replies
        if r.status == 200
    )
    counter = t.post(
        t.seller,
        f"/offers/{oid}/counter-review",
        dict(expected_version=1, qty_kg=300, rate_paise_per_kg=2499, pickup=t.pickup),
    )
    t.approve(t.seller, counter)
    refused = t.send(t.buyer, f"/offers/{oid}/approval-review", {"expected_version": 2})
    check.assert_comp_12_partial_consent_race_and_counteroffer(
        t.stock(t.lot)["offers"], refused.status
    )
    return t.result(
        "offers_per_grant",
        1,
        t.stock(t.lot)["offers"],
        counter_approval_status=refused.status,
    )


def standalone(driver):
    t = Trade(driver)
    goal = t.goal(500, 1280000)
    bypass = t.send(
        t.buyer,
        "/offers/standalone-review",
        dict(t.terms(), goal_id=goal["id"], independent=True),
    )
    oid, final = t.pending(t.standalone())
    outcome = t.approve(t.seller, final)
    receipt = t.read(t.buyer, "/agreements/" + outcome["agreement_id"])
    check.assert_comp_19_goalless_and_no_payment_delivery(
        t.before["kg"],
        t.stock(t.lot)["kg"],
        receipt["terms"]["qty_kg"],
        bypass.status,
        receipt,
    )
    return t.result(
        "standalone_receipt",
        1,
        t.state(oid)["agreement_count"],
        bypass_status=bypass.status,
    )


def golden(driver):
    t = Trade(driver)
    goal = t.goal(500, 1280000)
    oid, final = t.pending(t.linked(goal, consent=t.grant(goal)))
    first = t.stock(t.lot)
    result = t.approve(t.seller, final)
    receipt = t.read(t.buyer, "/agreements/" + result["agreement_id"])
    after = t.stock(t.lot)
    current = t.read(t.buyer, "/buyer/goals/" + goal["id"])
    progress = current["progress"]
    check.assert_comp_20_frozen_golden_partial_agreement(
        first["kg"],
        t.before["kg"],
        after["kg"],
        after["status"],
        receipt["terms"]["total_paise"],
        current["budget_paise"],
        progress["committed_qty_kg"],
        progress["remaining_qty_kg"],
        progress["remaining_budget_paise"],
    )
    return t.result(
        "remaining_cap_paise",
        530000,
        progress["remaining_budget_paise"],
        first=first,
        agreements=t.state(oid)["agreement_count"],
        progress=progress,
    )


COMMERCIAL_CASES = {
    "COMP-01": stock_race,
    "COMP-02": cap_race,
    "COMP-03": bilateral,
    "COMP-04": replay,
    "COMP-12": consent_race,
    "COMP-19": standalone,
    "COMP-20": golden,
}


def isolated(t):
    """Locks and failure seams only on the named local disposable test database."""
    from urllib.parse import urlparse
    from .config import LOCAL_HOSTS

    url = urlparse(t.dsn)
    if (
        url.hostname not in LOCAL_HOSTS
        or not url.path.startswith("/mv_test_")
        or urlparse(t.driver.config.base_url).hostname not in LOCAL_HOSTS
    ):
        raise BlockedExternalDependency(
            "LOCAL_ISOLATION", "Requires local mv_test_* disposable database"
        )
    expect(
        t.one("SELECT current_database() AS db")["db"] == url.path[1:],
        "Unexpected database",
    )


def blocked(conn):
    from time import monotonic, sleep

    until = monotonic() + 2
    while monotonic() < until:
        conn.execute("SELECT pg_stat_clear_snapshot()")
        row = conn.execute("""SELECT count(*) n FROM pg_stat_activity
                           WHERE datname=current_database() AND pg_backend_pid()=ANY(pg_blocking_pids(pid))""").fetchone()
        if row["n"]:
            return
        sleep(0.02)
    raise check.CommercialInvariantViolation("No real database lock wait observed")


def close_view(t):
    return t.post(t.seller, f"/listings/{t.lot}/close-review", {"expected_revision": 1})


def close_race(driver):
    from concurrent.futures import ThreadPoolExecutor

    t = Trade(driver)
    goal = t.goal()
    oid, final = t.pending(t.linked(goal))
    close = close_view(t)
    with ThreadPoolExecutor(1) as pool:
        with t.connect() as conn:
            conn.execute(
                "SELECT id FROM buyer_goals WHERE id=%s FOR UPDATE", (goal["id"],)
            )
            waiting = pool.submit(t.decide, t.seller, final)
            blocked(conn)
            closing = t.decide(t.seller, close)
            locked = waiting.done()
            expect(
                closing.status == 200 and not locked,
                "Close must complete independently of the goal lock",
            )
        lost = waiting.result(timeout=8)
    after = t.stock(t.lot)
    check.assert_comp_05_close_vs_commit(
        after["status"], after["committed"], t.before["kg"], locked
    )
    expect(
        lost.status == 409 and t.state(oid)["agreement_count"] == 0,
        "Closed lot was committed",
    )
    return t.result(
        "closed_remaining_kg", t.before["kg"], after["kg"], stale=lost.status
    )


def queued(t, sql, identifier, first, second):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(2) as pool:
        with t.connect() as conn:
            conn.execute(sql, (identifier,))
            a = pool.submit(first)
            blocked(conn)
            b = pool.submit(second)
            # Observe both workers before releasing the parent row.
            from time import monotonic, sleep

            until = monotonic() + 2
            while monotonic() < until:
                conn.execute("SELECT pg_stat_clear_snapshot()")
                row = conn.execute("""WITH RECURSIVE waits AS (
                      SELECT pg_backend_pid() AS id UNION
                      SELECT pid FROM pg_stat_activity a JOIN waits w ON w.id=ANY(pg_blocking_pids(a.pid))
                      WHERE datname=current_database()) SELECT count(*) AS n FROM waits""").fetchone()
                if row["n"] >= 3:
                    break
                sleep(0.02)
            else:
                raise check.CommercialInvariantViolation(
                    "Both writers did not wait on parent"
                )
        return a.result(timeout=10), b.result(timeout=10)


def revision_race(driver):
    t = Trade(driver)
    goal = t.goal(500, 1280000)
    path = "/buyer/goals/" + goal["id"]
    _, prior = t.pending(t.linked(goal, consent=t.grant(goal)))
    t.approve(t.seller, prior)
    t.lot = t.publish()
    t.before = t.stock(t.lot)
    terms = dict(t.terms(), qty_kg=200, expected_revision=goal["revision"])
    _, final = t.pending(t.post(t.buyer, path + "/offer-review", terms))
    before = t.stock(t.lot)
    lower = t.send(
        t.buyer,
        path,
        dict(expected_revision=goal["revision"], budget_paise=749999),
        "PATCH",
    )
    edit, stale = queued(
        t,
        "SELECT id FROM buyer_goals WHERE id=%s FOR UPDATE",
        goal["id"],
        lambda: t.send(
            t.buyer,
            path,
            dict(expected_revision=goal["revision"], budget_paise=1249999),
            "PATCH",
        ),
        lambda: t.decide(t.seller, final),
    )
    expect(edit.status == 200, "Goal change was not committed")
    after = t.stock(t.lot)
    check.assert_comp_06_goal_revision_vs_approval(
        lower.status, stale.status, after["agreements"], before["agreements"]
    )
    t.before = before
    return t.result(
        "prior_ledger_preserved",
        750000,
        t.read(t.buyer, path + "/progress")["committed_paise"],
        stale=stale.status,
    )


def counter_race(driver):
    t = Trade(driver)
    oid, prior = t.pending(t.standalone())
    before = t.state(oid)
    counter = t.post(
        t.seller,
        f"/offers/{oid}/counter-review",
        dict(expected_version=1, qty_kg=300, rate_paise_per_kg=2501, pickup=t.pickup),
    )
    changed, stale = queued(
        t,
        "SELECT id FROM listings WHERE id=%s FOR UPDATE",
        t.lot,
        lambda: t.decide(t.seller, counter),
        lambda: t.decide(t.seller, prior),
    )
    successful(changed)
    after = t.state(oid)
    check.assert_comp_07_counteroffer_vs_approval(
        after["version"], before["version"], stale.status, after["agreement_count"]
    )
    state = t.read(t.buyer, "/offers/" + oid)
    expect(
        not state["buyer_approved"] and not state["seller_approved"],
        "Counter inherited an approval",
    )
    return t.result(
        "new_terms_version", 2, after["version"], prior=before, actual=after
    )


def expiring(t):
    from zoneinfo import ZoneInfo

    now = t.one("SELECT clock_timestamp() AS stamp")["stamp"]
    t.pickup = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    end = now + timedelta(seconds=2.6)
    t.lot = t.publish(
        dict(t.lot_fields(), ready_on=t.pickup, available_until=end.isoformat())
    )
    t.before = t.stock(t.lot)
    return end


def expiry(driver):
    from concurrent.futures import ThreadPoolExecutor

    t = Trade(driver)
    end = expiring(t)
    oid, final = t.pending(t.standalone())
    with ThreadPoolExecutor(1) as pool:
        with t.connect() as conn:
            conn.execute(
                "SELECT id FROM listings WHERE id=%s FOR NO KEY UPDATE", (t.lot,)
            )
            decision = pool.submit(t.decide, t.seller, final)
            blocked(conn)
            wait = conn.execute(
                "SELECT extract(epoch FROM %s-clock_timestamp()) AS seconds", (end,)
            ).fetchone()["seconds"]
            expect(0 < wait < 3, "Could not observe pre-deadline wait")
            conn.execute("SELECT pg_sleep(%s)", (float(wait) + 0.08,))
            expect(not decision.done(), "Approval did not stay blocked")
        result = decision.result(timeout=8)
    state = t.state(oid)
    check.assert_comp_08_post_lock_expiry(
        result.status, state["offer_state"], state["agreement_count"]
    )
    return t.result(
        "expiry_kept_stock",
        t.before["kg"],
        t.stock(t.lot)["kg"],
        blocked_ms=int(wait * 1000),
    )


def late_prepare(driver):
    from concurrent.futures import ThreadPoolExecutor

    t = Trade(driver)
    close = close_view(t)
    with ThreadPoolExecutor(1) as pool:
        with t.connect() as conn:
            conn.execute(
                "SELECT id FROM users WHERE id=%s FOR UPDATE", (t.b["user_id"],)
            )
            later = pool.submit(
                t.send,
                t.buyer,
                "/offers/standalone-review",
                dict(t.terms(), independent=True),
            )
            blocked(conn)
            t.approve(t.seller, close)
        prepared = later.result(timeout=8)
    view = successful(prepared)
    effective = t.read(t.buyer, "/proposals/" + view["id"])["state"]
    decision = t.decide(t.buyer, view)
    delta = t.stock(t.lot)["offers"] - t.before["offers"]
    check.assert_comp_09_prepare_during_closure(
        prepared.status, effective, decision.status, delta
    )
    return t.result("effective_review", "STALE", effective, offer_delta=delta)


def close_children(driver):
    from concurrent.futures import ThreadPoolExecutor

    t = Trade(driver)
    g = t.goal(500, 1280000)
    consent = t.post(
        t.buyer,
        f"/buyer/goals/{g['id']}/partial-consent-review",
        dict(t.terms(), expected_revision=1),
    )
    offer = t.linked(g, consent=t.grant(g))
    close = close_view(t)
    with ThreadPoolExecutor(2) as pool:
        with t.connect() as conn:
            conn.execute(
                "SELECT id FROM buyer_goals WHERE id=%s FOR UPDATE", (g["id"],)
            )
            writers = [pool.submit(t.decide, t.buyer, x) for x in (consent, offer)]
            blocked(conn)
            t.approve(t.seller, close)
        codes = [writer.result(timeout=8).status for writer in writers]
    children = t.one(
        """SELECT count(*) AS n FROM partial_consents WHERE listing_id=%s
                      AND (source_proposal_id=%s OR bound_offer_id IS NOT NULL)""",
        t.lot,
        consent["id"],
    )["n"]
    check.assert_comp_10_offer_or_consent_vs_closure(
        codes, children + t.stock(t.lot)["offers"]
    )
    return t.result(
        "invalid_children", 0, children + t.stock(t.lot)["offers"], decisions=codes
    )


def lost_response(driver):
    t = Trade(driver)
    oid = t.approve(t.buyer, t.standalone())["offer_id"]
    key = uuid4().hex
    proposal = t.approval(t.buyer, oid)
    t.decide(t.buyer, proposal, key)  # deliberately discard the initial response
    t.approve(t.seller, t.approval(t.seller, oid))

    def projection(response):
        data = successful(response)
        return {
            **data,
            "recorded_action_outcome": data["recorded_action_outcome"]["status"],
            "current_offer_state": (data["current_offer_state"] or {}).get("state"),
        }

    replayed = projection(t.decide(t.buyer, proposal, key))
    actual = projection(t.buyer.action_status(key))
    expect(t.seller.action_status(key).status == 404, "Foreign recovery key visible")
    with t.connect() as conn:
        conn.execute("LOCK TABLE offers IN ACCESS EXCLUSIVE MODE")
        unavailable = projection(t.buyer.action_status(key))
    check.assert_comp_11_lost_response_reconciliation(
        replayed, actual, unavailable, t.state(oid)["agreement_count"] - 1
    )
    return t.result(
        "fresh_state",
        "COMMITTED",
        actual["current_offer_state"],
        unavailable=unavailable["current_state_status"],
    )


def rollback(driver):
    t = Trade(driver)
    g = t.goal()
    oid, final = t.pending(t.linked(g))
    path = "/buyer/goals/" + g["id"] + "/progress"

    def observations():
        return t.one(
            """SELECT count(*) FILTER(WHERE actor_id=%s) AS second,
             count(*) FILTER(WHERE actor_id=%s) AS first,
             (SELECT count(*) FROM activity_events WHERE entity_id=%s) AS events
             FROM offer_approvals WHERE offer_id=%s""",
            t.s["user_id"],
            t.b["user_id"],
            oid,
            oid,
        )

    before = observations()
    ledger = t.read(t.buyer, path)["committed_paise"]
    with t.connect() as conn:
        conn.execute("LOCK TABLE activity_events IN SHARE MODE")
        failed = t.decide(t.seller, final)
    after = observations()
    stock = t.stock(t.lot)
    check.assert_comp_14_rollback_atomicity(
        failed.status,
        after["second"],
        stock["agreements"],
        stock["kg"] - t.before["kg"],
        t.read(t.buyer, path)["committed_paise"] - ledger,
        after["events"] - before["events"],
        after["first"] == 1,
    )
    return t.result("rollback_unchanged", before, after, failed_status=failed.status)


COMMERCIAL_CASES.update(
    {
        "COMP-05": close_race,
        "COMP-06": revision_race,
        "COMP-07": counter_race,
        "COMP-08": expiry,
        "COMP-09": late_prepare,
        "COMP-10": close_children,
        "COMP-11": lost_response,
        "COMP-14": rollback,
    }
)


def decision_guards(driver):
    t = Trade(driver)
    goal = t.goal(500, 1280000)
    view = t.linked(goal, consent=t.grant(goal))
    path = "/proposals/" + view["id"] + "/decision"
    body = {"expected_hash": view["hash"], "decision": "APPROVE"}
    denied = [
        t.send(t.buyer, path, dict(body, source=source)).status
        for source in ("MODEL", "CHAT", "VOICE")
    ]
    denied.extend(
        [
            t.send(t.seller, path, body).status,
            t.send(t.buyer, path, dict(body, expected_hash="0" * 64)).status,
        ]
    )
    combined = t.send(t.buyer, path, dict(body, approve_agreement=True))
    both = t.send(
        t.buyer,
        f"/buyer/goals/{goal['id']}/partial-consent-review",
        dict(t.terms(), expected_revision=1, commit=True),
    )
    tossed = t.standalone()
    rejected = successful(t.decide(t.buyer, tossed, decision="REJECT"))
    expect(
        rejected["recorded_action_outcome"]["status"] == "REJECTED",
        "Rejection not preserved",
    )
    ignored = t.standalone()
    expect(
        t.read(t.buyer, "/proposals/" + ignored["id"])["state"] == "PENDING",
        "Dismissed review executed",
    )
    before = t.stock(t.lot)
    check.assert_comp_13_invalid_decisions_and_voice_only(
        denied, int(before != t.before)
    )
    oid = t.approve(t.buyer, view)["offer_id"]
    submitted = t.state(oid)
    manual = t.decide(t.buyer, t.approval(t.buyer, oid))
    expect(
        successful(manual)["recorded_action_outcome"]["status"]
        == "PENDING_OTHER_PARTY",
        "Manual approval missing",
    )
    counter = t.post(
        t.seller,
        f"/offers/{oid}/counter-review",
        dict(expected_version=1, qty_kg=300, rate_paise_per_kg=2511, pickup=t.pickup),
    )
    t.approve(t.seller, counter)
    current = t.read(t.buyer, "/offers/" + oid)
    check.assert_comp_13_r2_human_and_voice_authorization(
        manual_human_decision={
            "status": manual.status,
            "authenticated": t.buyer.me().status == 200,
            "csrf_valid": bool(t.buyer.csrf_token),
            "session_valid": t.buyer.me().json_data["user_id"] == t.b["user_id"],
            "terms_version_matched": submitted["version"] == 1,
            "expected_hash_matched": manual.status == 200,
            "not_expired": manual.status == 200,
            "consent_satisfied": bool(view["canonical_display"]["consent_id"]),
        },
        voice_human_decision={"status": denied[2], "active_challenge_valid": False},
        model_decision_statuses=denied[:1],
        ordinary_chat_assent_statuses=denied[1:2],
        combined_submit_and_approve_status=combined.status,
        combined_consent_and_agreement_status=both.status,
        offer_submit_created_approval=submitted["approval_count"] != 0,
        counteroffer_submit_created_approval=current["seller_approved"],
        counteroffer_invalidated_prior_approvals=not current["buyer_approved"],
        counteroffer_invalidated_prior_consent=current["consent_required"],
        shared_dialog_combined_backend_decisions=combined.status == 200
        or both.status == 200,
        unauthorized_consequential_deltas=int(before != t.before),
    )
    return t.result("unauthorized_writes", 0, int(before != t.before), denials=denied)


def lifecycle(driver):
    t = Trade(driver)
    old = t.lot
    review = t.post(
        t.seller,
        f"/listings/{old}/replace-review",
        dict(expected_revision=1, replacement=t.lot_fields()),
    )
    t.lot = t.approve(t.seller, review)["listing_id"]
    fresh = t.stock(t.lot)
    oid, final = t.pending(t.standalone())
    t.approve(t.seller, final)
    sold = t.stock(t.lot)
    replacement = t.lot
    end = expiring(t)
    offer = t.approve(t.buyer, t.standalone())["offer_id"]
    with t.connect() as conn:
        conn.execute(
            "SELECT pg_sleep(greatest(0,extract(epoch FROM %s-clock_timestamp())+.05))",
            (end,),
        )
    late = t.send(
        t.seller,
        f"/listings/{t.lot}/renew-review",
        dict(
            expected_revision=1, available_until=(end + timedelta(days=1)).isoformat()
        ),
    )
    expired = t.read(t.buyer, "/offers/" + offer)
    check.assert_comp_18_expiry_renew_replace_sold_out(
        late.status, expired["state"] != "EXPIRED", replacement, old, sold["status"]
    )
    t.lot, t.before = replacement, fresh
    return t.result("sold_remaining", 0, sold["kg"], sold=sold, late=late.status)


def isolated_server(probe):
    driver = probe.driver
    import os
    import socket
    import subprocess
    import sys
    from dataclasses import replace
    from pathlib import Path
    from time import monotonic, sleep
    from .pg_harness import Postgres16Harness

    root = Path(__file__).resolve().parents[2]
    rev = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()
    if rev != driver.config.expected_revision or subprocess.check_output(
        ["git", "status", "--porcelain", "--", "backend", "migrations"], cwd=root
    ):
        raise BlockedExternalDependency(
            "CHECKOUT_MISMATCH", "Restart requires the exact application checkout"
        )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cfg = replace(driver.config, base_url=f"http://127.0.0.1:{port}")
    local = C1CommercialDriver(cfg, Postgres16Harness(cfg))
    env = {
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(root / "backend"),
        "APP_REVISION": rev,
        "APP_ENV": "local",
        "COOKIE_SECURE": "0",
        "DISPOSABLE_DATABASE": "true",
        "DATABASE_URL": probe.dsn.replace("postgresql://", "postgresql+psycopg://", 1),
    }

    def start():
        proc = subprocess.Popen(
            [sys.executable, "-m", "bootstrap.serve", "--port", str(port)],
            cwd=root,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            end = monotonic() + 12
            while proc.poll() is None and monotonic() < end:
                try:
                    UserSessionClient(cfg).verify_target_identity()
                    return proc
                except BlockedExternalDependency:
                    sleep(0.1)
            raise RuntimeError("Isolated restart failed")
        except BaseException:
            stop(proc)
            raise

    def stop(proc):
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    return local, start, stop


def restart(driver):
    local, start, stop = isolated_server(Trade(driver))
    proc = start()
    try:
        t = Trade(local)
        oid, proposal = t.pending(t.standalone())
        key = uuid4().hex
        original = successful(t.decide(t.seller, proposal, key))
    finally:
        stop(proc)
    proc = start()
    try:
        actual = successful(t.decide(t.seller, proposal, key))
        expect(
            actual["replayed"]
            and actual["recorded_action_outcome"]
            == original["recorded_action_outcome"],
            "Restart replay changed",
        )
        check.assert_comp_15_restart_persistence(
            original["agreement_id"],
            actual["agreement_id"],
            t.state(oid)["agreement_count"],
        )
        return t.result("durable_agreements", 1, t.state(oid)["agreement_count"])
    finally:
        stop(proc)


COMMERCIAL_CASES.update(
    {"COMP-13": decision_guards, "COMP-15": restart, "COMP-18": lifecycle}
)


def local_app(t):
    """In-process probes must resolve to the exact same local app and disposable database."""
    import os
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    rev = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()
    if (
        rev != t.driver.config.expected_revision
        or os.getenv("APP_REVISION") != rev
        or os.getenv("APP_ENV") != "local"
        or os.getenv("DISPOSABLE_DATABASE") != "true"
        or os.getenv("DATABASE_URL", "").replace(
            "postgresql+psycopg://", "postgresql://", 1
        )
        != t.dsn
        or subprocess.check_output(
            ["git", "status", "--porcelain", "--", "backend", "migrations"], cwd=root
        )
    ):
        raise BlockedExternalDependency(
            "CHECKOUT_MISMATCH", "Requires matching local checkout and isolated DB"
        )
    try:
        from adapters import access
    except ImportError as exc:
        raise BlockedExternalDependency(
            "LOCAL_BACKEND", "Requires installed backend on PYTHONPATH"
        ) from exc
    expect(
        Path(access.__file__).resolve() == root / "backend/adapters/access.py",
        "Wrong app imported",
    )
    with access.engine.connect() as conn:
        expect(
            conn.exec_driver_sql(
                "SELECT count(*) FROM users WHERE id=%s", (t.s["user_id"],)
            ).scalar()
            == 1,
            "Local application database differs",
        )
    return next(c.value for c in t.seller.cookie_jar if c.name == "mv_session")


def cancel_cas(driver):
    from time import monotonic

    t = Trade(driver)
    token = local_app(t)
    from adapters import wishu_http
    from adapters.access import Sql, engine
    from adapters.identity_http import authenticate
    from intelligence.contracts import TurnRequest

    first = str(uuid4())
    draft = t.post(
        t.seller,
        "/wishu/turn",
        {
            "client_turn_id": first,
            "modality": "TEXT",
            "text": "Sell Tomato 51 kg at ₹25 per kg",
        },
    )
    expect(draft["outcome"] == "DRAFT", "Missing seller task")
    expect(
        t.post(t.seller, f"/wishu/turns/{first}/cancel", {}) == draft,
        "Cancel rewrote completed turn",
    )

    def snapshot():
        return t.one(
            "SELECT version,to_jsonb(d) AS content FROM produce_drafts d WHERE id=%s AND seller_id=%s",
            draft["task_ref"]["id"],
            t.s["user_id"],
        )

    before = snapshot()
    with engine.connect() as conn:
        p = authenticate(Sql(conn), token)
    request = TurnRequest(client_turn_id=uuid4(), modality="TEXT", text="at ₹29 per kg")
    late = wishu_http._claim(p, request, None)
    expect(str(late.task.id) == draft["task_ref"]["id"], "Wrong active draft")
    cancel = t.post(t.seller, f"/wishu/turns/{request.client_turn_id}/cancel", {})
    out = wishu_http._finish(p, late, None, None, monotonic() + 15, None)
    after = snapshot()
    check.assert_comp_16_wishu_generation_cancel_cas(
        out.outcome != "CANCELLED",
        cancel["outcome"],
        before["version"],
        after["version"],
    )
    expect(
        after == before and out.model_dump(mode="json") == cancel,
        "Late turn changed saved state",
    )
    return t.result("late_outcome", "CANCELLED", out.outcome, version=after["version"])


def lock_retry(driver):
    """Use real transactions with deterministic SQLSTATE injection. No production hook."""
    import re

    t = Trade(driver)
    token = local_app(t)
    from fastapi.testclient import TestClient
    from sqlalchemy import event
    from adapters.access import engine
    from bootstrap.app import app

    goal = t.goal(cap=753189)
    oid, view = t.pending(t.linked(goal))
    sequence = []
    attempts = []
    signals = ["40001", "40P01", "40001", "40001", "40P01"]

    def observe(conn, cursor, statement, params, context, many):
        sql = " ".join(statement.lower().split())
        if sql.startswith("insert into idempotency"):
            attempts.append(1)
            if signals:
                code = signals.pop(0)
                cursor.execute(
                    "DO $$ BEGIN RAISE EXCEPTION 'fixture' USING ERRCODE = '"
                    + code
                    + "'; END $$"
                )
            sequence.append("idempotency")
        if " for no key update" in sql or " for update" in sql:
            sequence.append(re.search(r"\bfrom (\w+)", sql).group(1))

    with TestClient(
        app, base_url="http://127.0.0.1", cookies={"mv_session": token}
    ) as client:

        def approve():
            response = client.post(
                f"/api/v1/proposals/{view['id']}/decision",
                json={"decision": "APPROVE", "expected_hash": view["hash"]},
                headers={
                    "X-CSRF-Token": t.seller.csrf_token,
                    "Origin": "http://127.0.0.1",
                    "Idempotency-Key": uuid4().hex,
                },
            )
            t.codes.append(response.status_code)
            return response

        event.listen(engine, "before_cursor_execute", observe)
        try:
            rejected = approve()
            expect(
                len(attempts) == 3
                and rejected.status_code == 409
                and "RETRY" in rejected.text,
                "Unbounded or unsafe retry",
            )
            expect(
                t.state(oid)["agreement_count"] == 0 and t.stock(t.lot)["kg"] == 300,
                "Exhausted retry mutated state",
            )
            accepted = approve()
            expect(
                len(attempts) == 6
                and accepted.status_code == 200
                and accepted.json()["agreement_id"],
                "Retry recovery failed",
            )
        finally:
            event.remove(engine, "before_cursor_execute", observe)
    expect(
        set(sequence)
        >= {
            "idempotency",
            "buyer_goals",
            "listings",
            "offers",
            "proposals",
            "offer_approvals",
        },
        "Missing lock observations",
    )
    check.assert_comp_17_lock_order_and_retry([sequence], [rejected.text], "753189")
    return t.result(
        "committed_once",
        1,
        t.state(oid)["agreement_count"],
        locks=sequence,
        synthetic_sqlstate_attempts=len(attempts),
    )


COMMERCIAL_CASES.update({"COMP-16": cancel_cas, "COMP-17": lock_retry})
