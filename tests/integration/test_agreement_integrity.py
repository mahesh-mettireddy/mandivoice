"""G07/G08. Real concurrent PostgreSQL transactions, fictional data in a fresh private schema."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy.exc import IntegrityError

from adapters.access import Sql, engine
from adapters.farmer_http import handlers as supply_handlers
from authorization import review
from commerce import agreements as m
from commerce import procurement, supply
from shared.core import Fault, Principal, canonical

HANDLERS = {**m.handlers, **supply_handlers}


@pytest.fixture(scope="module")
def sql():
    schema = "c07_" + uuid4().hex

    @contextmanager
    def transaction(snapshot=False):
        with engine.begin() as conn:
            if snapshot:
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            conn.exec_driver_sql(f"SET LOCAL search_path={schema}")
            yield Sql(conn)

    with engine.begin() as conn:
        assert conn.dialect.server_version_info[0] == 16
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        conn.exec_driver_sql(f"SET LOCAL search_path={schema}")
        chain = ScriptDirectory(str(Path(__file__).resolve().parents[2] / "migrations"))
        with Operations.context(MigrationContext.configure(conn)):
            for rev in reversed(list(chain.walk_revisions())):
                rev.module.upgrade()
    try:
        yield transaction
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")


def actor(u, role, locality):
    p = Principal(uuid4(), role, uuid4())
    u.run(
        """INSERT INTO users(id,username,password_hash,role)
        VALUES(:id,:name,'synthetic-unusable',:role)""",
        id=p.user_id,
        name=uuid4().hex,
        role=role,
    )
    u.run(
        """INSERT INTO profiles(user_id,display_name,language,locality_id)
        VALUES(:uid,'Synthetic participant','en',:loc)""",
        uid=p.user_id,
        loc=locality,
    )
    u.run(
        """INSERT INTO sessions(id,user_id,token_hash,csrf_hash,expires_at)
        VALUES(:id,:actor,:tok,:csrf,clock_timestamp()+interval '15 minutes')""",
        id=p.session_id,
        actor=p.user_id,
        tok=uuid4().hex,
        csrf=uuid4().hex,
    )
    return p


def accept(u, actor, q, key=None):
    return review.decide(u, actor, q["id"], key or uuid4().hex, "APPROVE", q["hash"], HANDLERS)[0]


class Trade:
    def __init__(self, sql):
        self.sql = sql
        self.crop = uuid4()
        self.place = uuid4()
        self.pickup = (datetime.now(UTC) + timedelta(days=2)).date()
        with sql() as u:
            u.run(
                """INSERT INTO localities(id,pin,office_name,district,state,source_version,source_ref)
                     VALUES(:id,'999999','Test','Test','Test','synthetic',:ref)""",
                id=self.place,
                ref=uuid4().hex,
            )
            u.run(
                "INSERT INTO commodities(id,canonical_name,kind) VALUES(:id,:name,'vegetable')",
                id=self.crop,
                name="Synthetic " + self.crop.hex,
            )
            self.s = actor(u, "SELLER", self.place)
            self.b = actor(u, "BUYER", self.place)
            self.other = actor(u, "BUYER", self.place)
        self.lot = self.publish()

    def publish(self):
        with self.sql() as u:
            draft = supply.draft(
                u,
                self.s,
                supply.DraftFields(
                    commodity_id=self.crop,
                    locality_id=self.place,
                    pickup_mode="BUYER_PICKUP",
                    ready_on=self.pickup,
                    available_until=u.now() + timedelta(days=5),
                    qty_kg=300,
                    ask_rate_paise_per_kg=2500,
                    divisible=True,
                ),
            )
            publish = supply.publish(u, self.s, draft["id"], supply.Review(expected_revision=1))
        return self.decide(self.s, publish)["listing_id"]

    def goal(self, qty=500, cap=1280000):
        with self.sql() as u:
            return procurement.create(
                u,
                self.b,
                procurement.GoalInput.model_validate(
                    {
                        "commodity_id": self.crop,
                        "qty_kg": qty,
                        "budget_mode": "CAPPED",
                        "budget_paise": cap,
                        "locality_scope": {"mode": "ANY"},
                        "grade_policy": {"mode": "ANY"},
                        "pickup_mode": "BUYER_PICKUP",
                        "allow_multiple": True,
                        "needed_by": self.pickup,
                        "status": "ACTIVE",
                    }
                ),
            )["id"]

    def decide(self, p, q, key=None):
        with self.sql() as u:
            return accept(u, p, q, key)

    def standalone(self, p=None):
        with self.sql(True) as u:
            return m.standalone(
                u,
                p or self.b,
                m.Independent(
                    listing_id=self.lot,
                    independent=True,
                    qty_kg=300,
                    rate_paise_per_kg=2500,
                    pickup=self.pickup,
                ),
            )

    def consent(self, goal):
        with self.sql(True) as u:
            return m.request_consent(
                u,
                self.b,
                goal,
                m.GoalTerms(
                    listing_id=self.lot,
                    expected_revision=1,
                    qty_kg=300,
                    rate_paise_per_kg=2500,
                    pickup=self.pickup,
                ),
            )

    def linked(self, goal, consent=None, lot=None, rate=2500):
        with self.sql(True) as u:
            return m.linked(
                u,
                self.b,
                goal,
                m.GoalOffer(
                    listing_id=lot or self.lot,
                    expected_revision=1,
                    consent_id=consent,
                    qty_kg=300,
                    rate_paise_per_kg=rate,
                    pickup=self.pickup,
                ),
            )

    def approve(self, p, oid, v=1, action="APPROVE_OFFER"):
        with self.sql(True) as u:
            return m.review(u, p, oid, m.Existing(expected_version=v), action)

    def close(self):
        with self.sql(True) as u:
            return supply.change(u, self.s, self.lot, supply.Review(expected_revision=1))

    def race(self, *commands):
        # Acquire distinct connections and force transactions to overlap before the contested claim.
        barrier = Barrier(len(commands), timeout=8)

        def run(command):
            with self.sql() as u:
                barrier.wait()
                return command(u)

        with ThreadPoolExecutor(max_workers=len(commands)) as pool:
            futures = [pool.submit(run, c) for c in commands]
            return [f.result(timeout=15) for f in futures]

    def state(self, oid, p=None):
        with self.sql(True) as u:
            return m.thread(u, p or self.b, oid)

    def stock(self):
        with self.sql() as u:
            return u.one("SELECT remaining_qty_kg FROM listings WHERE id=:id", id=self.lot)[
                "remaining_qty_kg"
            ]


@pytest.fixture()
def t(sql):
    return Trade(sql)


def test_consent_exact_scope_progress_privacy_and_immutable_receipt(t):
    goal = t.goal()
    with pytest.raises(Fault, match="CONSENT_REQUIRED"):
        t.linked(goal)
    consent = t.consent(goal)
    assert consent["canonical_display"]["remaining_if_others_fail_kg"] == 200
    cid = t.decide(t.b, consent)["consent_id"]
    with pytest.raises(Fault):
        t.linked(goal, cid, rate=2501)
    oid = t.decide(t.b, t.linked(goal, cid))["offer_id"]
    assert t.stock() == 300
    payload = t.approve(t.s, oid)
    buyer = t.approve(t.b, oid)
    assert t.decide(t.b, buyer)["status"] == "PENDING_OTHER_PARTY"
    assert t.stock() == 300
    result = t.decide(t.s, payload)
    assert result["status"] == "COMMITTED" and t.stock() == 0
    with t.sql() as u:
        summary = procurement.get_goal(u, t.b, goal)
        assert summary["budget_paise"] == 1280000
        assert summary["progress"]["remaining_qty_kg"] == 200
        assert summary["progress"]["remaining_budget_paise"] == 530000
        receipt = m.receipt(u, t.s, result["agreement_id"])
        assert receipt["terms"]["total_paise"] == 750000
        assert receipt == m.receipt(u, t.b, result["agreement_id"])
        with pytest.raises(Fault, match="NOT_FOUND"):
            m.receipt(u, t.other, result["agreement_id"])
        seller_data = canonical(
            [
                t.state(oid, t.s),
                payload,
                result,
                receipt,
                u.all("SELECT safe_payload FROM activity_events WHERE recipient_id=:s", s=t.s.user_id),
            ]
        )
        for private in (str(goal), "goal_id", "budget", "consent_id", "1280000", "530000"):
            assert private not in seller_data
    with pytest.raises(IntegrityError):
        with t.sql() as u:
            u.run("UPDATE agreements SET committed_at=clock_timestamp() WHERE offer_id=:id", id=oid)


def test_duplicate_bind_attempt_and_counter_requires_new_consent(t):
    goal = t.goal()
    cid = t.decide(t.b, t.consent(goal))["consent_id"]
    first = t.linked(goal, cid)
    second = t.linked(goal, cid)
    results = t.race(lambda u: accept(u, t.b, first), lambda u: accept(u, t.b, second))
    assert sorted(r["status"] for r in results) == ["STALE", "SUBMITTED"]
    oid = next(r["offer_id"] for r in results if r["status"] == "SUBMITTED")
    assert t.decide(t.b, t.approve(t.b, oid))["status"] == "PENDING_OTHER_PARTY"
    old = t.approve(t.s, oid)
    with t.sql(True) as u:
        counter = m.counter(
            u, t.s, oid, m.Counter(expected_version=1, qty_kg=300, rate_paise_per_kg=2475, pickup=t.pickup)
        )
    assert t.decide(t.s, counter)["status"] == "COUNTERED"
    assert t.decide(t.s, old)["status"] == "STALE"
    updated = t.state(oid)
    assert not updated["buyer_approved"] and updated["consent_required"]
    with pytest.raises(Fault):
        t.approve(t.b, oid, 2)
    assert t.decide(t.s, t.approve(t.s, oid, 2))["status"] == "PENDING_OTHER_PARTY"
    assert t.decide(t.b, t.approve(t.b, oid, 2, "PARTIAL_CONSENT"))["status"] == "CONSENT_GRANTED"
    assert t.decide(t.b, t.approve(t.b, oid, 2))["status"] == "COMMITTED"
    assert t.state(oid)["terms"]["total_paise"] == 742500


def test_simultaneous_approvals_and_replay(t):
    oid = t.decide(t.b, t.standalone())["offer_id"]
    buy = t.approve(t.b, oid)
    sell = t.approve(t.s, oid)
    outcomes = t.race(lambda u: accept(u, t.b, buy), lambda u: accept(u, t.s, sell))
    assert sorted(r["status"] for r in outcomes) == ["COMMITTED", "PENDING_OTHER_PARTY"]
    assert t.stock() == 0
    for original, (p, q) in zip(outcomes, [(t.b, buy), (t.s, sell)], strict=True):
        assert canonical(original) == canonical(t.decide(p, q))
        assert t.state(oid, p)["state"] == "COMMITTED"
    with t.sql() as u:
        assert len(u.all("SELECT id FROM agreements WHERE offer_id=:o", o=oid)) == 1
        assert len(u.all("SELECT actor_id FROM offer_approvals WHERE offer_id=:o", o=oid)) == 2
        assert (
            len(u.all("SELECT id FROM activity_events WHERE entity_id=:o AND event_type='COMMITTED'", o=oid))
            == 2
        )


def test_same_key_concurrent_replay_and_mismatch(t):
    first = t.standalone()
    key = uuid4().hex
    a, b = t.race(*[lambda u: accept(u, t.b, first, key)] * 2)
    assert canonical(a) == canonical(b)
    assert t.stock() == 300
    with pytest.raises(Fault, match="IDEMPOTENCY_MISMATCH"):
        t.decide(t.b, t.standalone(), key)
    with t.sql() as u:
        assert len(u.all("SELECT id FROM offers WHERE listing_id=:l", l=t.lot)) == 1


@pytest.mark.parametrize("same_goal", [False, True])
def test_competing_distinct_offers_single_winner(t, same_goal):
    second = t.b if same_goal else t.other
    if same_goal:
        g = t.goal(300, 750000)
        first = t.linked(g)
        other = t.linked(g, lot=t.publish())
    else:
        first = t.standalone()
        other = t.standalone(t.other)
    ids = []
    for p, proposal in [(t.b, first), (second, other)]:
        oid = t.decide(p, proposal)["offer_id"]
        ids.append(oid)
        assert t.decide(p, t.approve(p, oid))["status"] == "PENDING_OTHER_PARTY"
    a, b = [t.approve(t.s, oid) for oid in ids]
    results = t.race(lambda u: accept(u, t.s, a), lambda u: accept(u, t.s, b))
    assert sorted(r["status"] for r in results) == ["COMMITTED", "STALE"]
    with t.sql() as u:
        assert len(u.all("SELECT id FROM agreements WHERE offer_id=ANY(:ids)", ids=ids)) == 1
        assert len(u.all("SELECT actor_id FROM offer_approvals WHERE offer_id=ANY(:ids)", ids=ids)) == 3
        if same_goal:
            assert procurement.get_goal(u, t.b, g)["progress"]["remaining_budget_paise"] == 0
        else:
            assert t.stock() == 0
            assert sorted(t.state(oid, t.s)["state"] for oid in ids) == ["CANCELLED", "COMMITTED"]


@pytest.mark.parametrize("against", ["SUBMIT", "COMMIT", "CONSENT"])
def test_close_vs_creation_or_final_commit(t, against):
    if against == "COMMIT":
        oid = t.decide(t.b, t.standalone())["offer_id"]
        assert t.decide(t.s, t.approve(t.s, oid))["status"] == "PENDING_OTHER_PARTY"
        target = t.approve(t.b, oid)
    elif against == "CONSENT":
        target = t.consent(t.goal())
    else:
        target = t.standalone()
    close = t.close()
    closed, other = t.race(lambda u: accept(u, t.s, close), lambda u: accept(u, t.b, target))
    if closed["status"] == "CLOSED":
        assert other["status"] in ({"STALE", "CONSENT_GRANTED"} if against == "CONSENT" else {"STALE"})
        assert t.stock() == 300
        if against == "COMMIT":
            assert t.state(oid)["state"] == "CANCELLED"
        if other["status"] == "CONSENT_GRANTED":
            with t.sql() as u:
                consent = u.one("SELECT goal_id FROM partial_consents WHERE id=:cid", cid=other["consent_id"])
            with pytest.raises(Fault):
                t.linked(consent["goal_id"], other["consent_id"])
    else:
        assert closed["status"] == "STALE"
        assert other["status"] == {"SUBMIT": "SUBMITTED", "COMMIT": "COMMITTED"}[against]
    with t.sql() as u:
        assert not u.one(
            """SELECT 1 FROM listings l JOIN offers o ON l.id=o.listing_id
             WHERE l.id=:id AND l.status='CLOSED' AND o.state='OPEN'""",
            id=t.lot,
        )


def test_goal_revision_vs_second_approval(t):
    gid = t.goal(300, 750000)
    oid = t.decide(t.b, t.linked(gid))["offer_id"]
    assert t.decide(t.b, t.approve(t.b, oid))["status"] == "PENDING_OTHER_PARTY"
    final = t.approve(t.s, oid)

    def revise(u):
        try:
            procurement.patch(u, t.b, gid, procurement.GoalPatch(expected_revision=1, budget_paise=0))
            return "REVISED"
        except Fault as exc:
            return exc.code

    a, b = t.race(revise, lambda u: accept(u, t.s, final))
    assert (a, b["status"], t.stock()) in {("REVISED", "STALE", 300), ("COMMITTED_LIMIT", "COMMITTED", 0)}


def test_counter_vs_approval(t):
    oid = t.decide(t.b, t.standalone())["offer_id"]
    assert t.decide(t.b, t.approve(t.b, oid))["status"] == "PENDING_OTHER_PARTY"
    final = t.approve(t.s, oid)
    with t.sql(True) as u:
        counter = m.counter(
            u, t.s, oid, m.Counter(expected_version=1, qty_kg=300, rate_paise_per_kg=2511, pickup=t.pickup)
        )
    a, b = t.race(lambda u: accept(u, t.s, final), lambda u: accept(u, t.s, counter))
    state = t.state(oid)
    if a["status"] == "COMMITTED":
        assert b["status"] == "STALE" and state["terms"]["rate_paise_per_kg"] == 2500
    else:
        assert a["status"] == "STALE" and b["status"] == "COUNTERED"
        assert state["terms"]["rate_paise_per_kg"] == 2511
        assert not state["buyer_approved"] and not state["seller_approved"]
        assert t.stock() == 300


def test_snapshot_prepare_inserted_after_close_is_effectively_stale(t):
    close = t.close()
    with t.sql(True) as u:
        # Read a snapshot, then close in an independent committed transaction. The
        # prepare-only FK checks still succeed. Physical PENDING cannot be trusted.
        assert u.one("SELECT status FROM listings WHERE id=:lot", lot=t.lot)["status"] == "PUBLISHED"
        assert t.decide(t.s, close)["status"] == "CLOSED"
        late = m.standalone(
            u,
            t.b,
            m.Independent(
                listing_id=t.lot, independent=True, qty_kg=300, rate_paise_per_kg=2500, pickup=t.pickup
            ),
        )
    with t.sql() as u:
        row = review.lookup(u, t.b, late["id"])
        assert row["state"] == "PENDING" and review.effective(u, t.b, row, HANDLERS) == "STALE"
    assert t.decide(t.b, late)["status"] == "STALE"
    assert t.stock() == 300


def test_close_does_not_take_buyer_goal_lock(t):
    goal = t.goal(300, 750000)
    oid = t.decide(t.b, t.linked(goal))["offer_id"]
    close = t.close()
    with t.sql() as blocked:
        blocked.one("SELECT id FROM buyer_goals WHERE id=:g FOR UPDATE", g=goal)
        with t.sql() as independent:
            independent.run("SET LOCAL lock_timeout='500ms'")
            assert accept(independent, t.s, close)["status"] == "CLOSED"
    assert t.state(oid)["state"] == "CANCELLED"


def test_expiry_waiting_for_parent_lock(t):
    view = t.standalone()
    with t.sql() as u:
        row = review.lookup(u, t.b, view["id"])
        shorter = review.prepare(
            u,
            t.b,
            row["action_kind"],
            row["target_kind"],
            row["target_id"],
            row["canonical_payload"],
            row["expected_versions"],
            listing_id=t.lot,
            expires_at=u.now() + timedelta(seconds=1),
        )
    with ThreadPoolExecutor(max_workers=1) as pool:
        with t.sql() as blocker:
            blocker.one("SELECT id FROM listings WHERE id=:lot FOR NO KEY UPDATE", lot=t.lot)
            attempt = pool.submit(t.decide, t.b, shorter)
            blocker.one("SELECT pg_sleep(1.1)")
            assert not attempt.done()
        assert attempt.result(timeout=4)["status"] == "EXPIRED"
    assert t.stock() == 300


def test_rejection_no_effect_and_replay(t):
    q = t.standalone()
    with t.sql() as u:
        assert (
            review.decide(u, t.b, q["id"], uuid4().hex, "REJECT", q["hash"], HANDLERS)[0]["status"]
            == "REJECTED"
        )
    assert t.decide(t.b, q)["status"] == "REJECTED"
    with t.sql() as u:
        assert not u.one("SELECT 1 FROM offers WHERE listing_id=:lot", lot=t.lot)


def test_seller_counter_over_cap_has_no_private_outcome(t):
    goal = t.goal(300, 750000)
    oid = t.decide(t.b, t.linked(goal))["offer_id"]
    with t.sql(True) as u:
        counter = m.counter(
            u, t.s, oid, m.Counter(expected_version=1, qty_kg=300, rate_paise_per_kg=4000, pickup=t.pickup)
        )
    assert t.decide(t.s, counter)["status"] == "COUNTERED"
    assert t.decide(t.s, t.approve(t.s, oid, 2))["status"] == "PENDING_OTHER_PARTY"
    assert "budget" not in canonical(t.state(oid, t.s))
    assert t.state(oid)["stale"]
    with pytest.raises(Fault, match="BUDGET_EXCEEDED"):
        t.approve(t.b, oid, 2)
    assert t.stock() == 300


@pytest.mark.parametrize("gemini", [False, True])
@pytest.mark.parametrize("text,tool", [
    ("accept the onion offer", "prepare_agreement_review"),
    ("reject the onion offer", "prepare_reject"),
    ("counter onion at ₹25/kg", "prepare_counter"),
])
def test_wishu_wrong_selected_commodity(t, monkeypatch, text, tool, gemini):
    """Use real PostgreSQL records and the Gemini adapter with a synthetic transport."""
    import asyncio
    from time import monotonic
    from unittest.mock import AsyncMock
    from adapters.google_gemini import GoogleGemini
    from intelligence.contracts import (REGISTRY, Clarify, FieldPatch, ModelInterpretation,
                                        ModelRequest, Selection, Target, TurnRequest)
    from intelligence.numbers import mentions, validate_interpretation
    from intelligence.tools import execute
    from market import reference

    oid = t.decide(t.b, t.standalone())["offer_id"]
    target = Target(kind="OFFER", id=oid)
    model = None
    if gemini:
        req = ModelRequest(role="SELLER", locale="en", allowed_tools=sorted(REGISTRY["SELLER"]),
                           transcript=text, target=target)
        patches = [FieldPatch(field="rate_paise_per_kg", op="SET", source_quote="25",
                              proposed_value=2500, target=target)] if tool=="prepare_counter" else []
        answer = ModelInterpretation(intent="PREPARE_REVIEW", target=target, requested_tool=tool,
                                     ambiguity=None, patches=patches)
        transport = AsyncMock()
        transport.post.return_value = {"candidates":[{"finishReason":"STOP","content":{
            "parts":[{"text":answer.model_dump_json()}]}}]}
        adapter = GoogleGemini("test-project", "global", "gemini-test-model", transport)
        model = asyncio.run(adapter.interpret(req, monotonic()+2))
        validate_interpretation(req, model, mentions(text))

    with t.sql(True) as u:
        aliases = reference.aliases(u) + [("tomato", t.crop), ("onion", uuid4())]
        monkeypatch.setattr(reference, "aliases", lambda u: aliases)
        selection = Selection(kind="OFFER", id=oid, version=1)
        turn = TurnRequest(modality="TEXT", text=text, client_turn_id=uuid4(), ui_context=selection)
        before = u.all("SELECT id FROM proposals WHERE offer_id=:id", id=oid)
        with pytest.raises(Clarify, match="target"):
            execute(u,t.s,turn,None,"en",{},model)
        assert u.all("SELECT id FROM proposals WHERE offer_id=:id", id=oid) == before
        assert m.offer_state(u,t.s,oid)["version"] == 1
        valid = turn.model_copy(update={"text": text.replace("onion","tomato")})
        assert execute(u,t.s,valid,None,"en",{},None).outcome == "APPROVAL_REQUIRED"


def test_wishu_listing_crop_mismatch_does_not_prepare(t, monkeypatch):
    from intelligence.contracts import Clarify, Selection, Task, TurnRequest
    from intelligence.tools import execute
    from market import reference

    goal = Task(kind="GOAL", id=t.goal(), revision=1)
    onion = uuid4()
    monkeypatch.setattr(reference, "aliases", lambda u: [("tomato",t.crop),("onion",onion)])
    with t.sql(True) as u:
        listing = Selection(kind="LISTING",id=t.lot,version=1)
        before = u.all("SELECT id FROM proposals WHERE listing_id=:id",id=t.lot)
        for actor,task,text in [(t.s,None,"close onion listing"),
                                (t.b,goal,f"consent onion 300 kg at ₹25/kg pickup {t.pickup}")]:
            turn = TurnRequest(client_turn_id=uuid4(),modality="TEXT",text=text,ui_context=listing)
            with pytest.raises(Clarify, match="target"):
                execute(u,actor,turn,task,"en",{})
        assert u.all("SELECT id FROM proposals WHERE listing_id=:id",id=t.lot) == before
