"""M06/M08/M09 application outputs compared to the independent C08 checks."""

from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta
from uuid import UUID

from . import commerce_market_suite as check
from .api_client import UserSessionClient
from .live_commerce import Trade, expect, local_app, register, successful
from .live_identity import observation
from .live_boundaries import bounds, conversions, snapshot_rows


def normalized(case, lots, plan, ids):
    # ExecutableLot in the oracle means published, divisible inventory eligible for
    # consideration. A positive result never grants approval or reserves stock.
    selected = plan["selected"]
    expect(
        len({str(x["listing_id"]) for x in selected}) == len(selected),
        "Repeated lot in production result",
    )
    expect(
        not plan.get("authorizes_commit") and "NO_RESERVATION" in plan["limitations"],
        "Plan granted authority",
    )
    expect(
        all(x["total_paise"] == x["qty_kg"] * x["rate_paise_per_kg"] for x in selected)
        and sum(x["total_paise"] for x in selected) == plan["total_paise"],
        "Invalid per-lot cost",
    )
    qty = plan["qty_kg"]
    expect(qty + plan["shortage_kg"] == case.requested_kg, "Shortage mismatch")
    status = (
        "ZERO_TARGET"
        if case.requested_kg == 0
        else "NO_SUPPLY"
        if not lots
        else "PARTIAL"
        if plan["shortage_kg"]
        else "OPTIMAL"
    )
    return dict(
        lots=[asdict(lot) for lot in lots],
        requested_kg=case.requested_kg,
        budget_mode=case.budget_mode.value,
        budget_paise=case.budget_paise,
        split_mode=case.split_mode.value,
        candidate_result=dict(
            case_id=case.case_id,
            status=status,
            executable=plan["inventory_kind"] == "LISTING"
            and all(l.source_kind.value == "PUBLISHED_LISTING" for l in lots),
            allocated_kg=qty,
            total_cost_paise=plan["total_paise"],
            shortfall_kg=plan["shortage_kg"],
            unused_budget_paise=plan["unused_budget_paise"],
            selected_versions={
                ids[str(x["listing_id"])]: x["version"] for x in selected
            },
            allocations={ids[str(x["listing_id"])]: x["qty_kg"] for x in selected},
        ),
    )


def seeded():
    from commerce.allocation import ListingLot, allocate
    from verification.oracle.randomized import generate_randomized_cases
    from verification.oracle.models import SplitMode

    cases = []
    for c in generate_randomized_cases(seed=20261212, count=1200):
        ids = {
            str(UUID(int=i)): lot.lot_id
            for i, lot in enumerate(sorted(c.lots, key=lambda x: x.lot_id), 1)
        }
        key = {v: UUID(k) for k, v in ids.items()}
        lots = [
            ListingLot(key[x.lot_id], x.stock_kg, x.rate_paise_per_kg, x.version)
            for x in c.lots
        ]
        # An undecided split is evaluated as single-lot in the reference harness.
        plan = allocate(
            c.requested_kg, c.budget_paise, c.split_mode == SplitMode.MULTI_LOT, lots
        )
        # Direct domain output has no inventory tag. Bind to its concrete input type.
        expect(
            all(type(x) is ListingLot for x in lots), "Expected only listing inventory"
        )
        cases.append(normalized(c, c.lots, dict(plan, inventory_kind="LISTING"), ids))
    return cases


def golden(t):
    from verification.oracle.eligibility import classify_candidates
    from verification.oracle.fixtures import get_golden_fixtures
    from verification.oracle.randomized import RandomizedCase

    initial = t.seller
    actors = {"SUP_A": (initial, t.s)}
    for label in ["SUP_B", "SUP_C"]:
        actor = UserSessionClient(t.driver.config)
        actors[label] = (actor, successful(register(actor, "SELLER")))
    current = {"LOT_A": t.lot}
    cases = []
    for name, f in get_golden_fixtures().items():
        for row in f.candidates:
            actor, me = actors[row.supplier_id]
            lid = current.get(row.record_id)
            if lid and t.stock(lid)["kg"] == row.stock_kg:
                continue
            if lid:
                view = t.post(
                    actor, f"/listings/{lid}/close-review", {"expected_revision": 1}
                )
                t.approve(actor, view)
            fields = dict(
                t.lot_fields(),
                locality_id=me["locality_id"],
                qty_kg=row.stock_kg,
                ask_rate_paise_per_kg=row.rate_paise_per_kg,
            )
            draft = t.post(actor, "/seller/drafts", fields)
            view = t.post(
                actor,
                f"/seller/drafts/{draft['id']}/publication-review",
                {"expected_revision": draft["version"]},
            )
            current[row.record_id] = t.approve(actor, view)["listing_id"]
        lots = classify_candidates(f.candidates, f.goal).executable_lots
        scope = sorted({actors[lot.supplier_id][1]["user_id"] for lot in lots})
        goal = t.post(
            t.buyer,
            "/buyer/goals",
            dict(
                commodity_id=t.crop,
                qty_kg=f.goal.requested_kg,
                pickup_mode="BUYER_PICKUP",
                locality_scope={"mode": "ANY"},
                grade_policy={"mode": "ANY"},
                needed_by=t.pickup,
                allow_multiple=True,
                budget_mode=f.goal.budget_mode.value,
                budget_paise=f.goal.budget_paise,
                supplier_mode="ONLY",
                supplier_ids=scope,
                status="ACTIVE",
            ),
        )
        plan = t.post(t.buyer, f"/buyer/goals/{goal['id']}/plan", {})
        ids = {current[x.lot_id]: x.lot_id for x in lots}
        expect(
            {
                x["listing_id"]
                for x in plan["considered"]
                if x["eligibility"] == "COMPATIBLE"
            }
            == set(ids),
            "Scope mismatch",
        )
        expect(
            plan["inventory_kind"] == "LISTING"
            and plan["supply_gap_kg"] == f.expected_physical_shortfall_kg
            and plan["budget_gap_kg"] == f.expected_budget_shortfall_kg
            and plan["extra_budget_paise"]
            == f.expected_additional_budget_for_full_paise,
            "Golden supply and cap gap mismatch",
        )
        case = RandomizedCase(
            name,
            lots,
            f.goal.requested_kg,
            f.goal.budget_mode,
            f.goal.budget_paise,
            f.goal.split_mode,
        )
        cases.append(normalized(case, lots, plan, ids))
    return cases


def allocator(t):
    cases = golden(t) + seeded()
    report = check.assert_c1_allocator_bridge(
        {"cases": cases, "required_case_ids": ["GOLDEN_" + name for name in "ABCD"]}
    )
    expect(report["all_required_present"], "Missing required golden fixture")
    batch = observation("oracle_cases", 1204, report["passed_cases"], t.codes)
    # Both obligations require the same batch. Evaluate once and preserve
    # separate application observations for the HTTP golden subset.
    golden_ids = {x["candidate_result"]["case_id"] for x in cases if x["candidate_result"]["case_id"].startswith("GOLDEN_")}
    return observation("golden_ids", 4, len(golden_ids), t.codes), batch


def recovery(t):
    g = t.goal(qty=300, cap=650000)
    path = "/buyer/goals/" + g["id"]

    def preview(**patch):
        return t.post(
            t.buyer,
            path + "/recovery-preview",
            dict(expected_revision=g["revision"], patch=patch),
        )

    cap = preview(budget_paise=700000)
    physical = preview(qty_kg=400)
    after = t.read(t.buyer, path)
    expect(
        g == after
        and cap["qty_kg"] == 280
        and physical["qty_kg"] == 260
        and physical["supply_gap_kg"] == 100
        and physical["extra_budget_paise"] is None
        and physical["read_only"]
        and t.stock(t.lot) == t.before,
        "Previews combined or modified original",
    )
    for expense, plan in [(None, cap), (0, physical), (700, cap)]:
        result = t.post(
            t.buyer,
            "/comparisons/buyer",
            dict(qty_kg=300, rate_paise_per_kg=2500, expenses_paise=expense),
        )
        check.assert_recovery_and_buyer_expenses(
            goal_revision_before_preview=g["revision"],
            goal_revision_after_preview=after["revision"],
            preview_payload=dict(
                plan, extra_budget_for_full_paise=plan["extra_budget_paise"]
            ),
            buyer_expense_comparison=dict(
                goods_cost_paise=result["gross_paise"],
                total_with_additional_paise=result["expenditure_paise"],
            ),
            goods_cost_paise=750000,
            additional_costs_paise=expense,
            expected_extra_budget_for_full_paise=50000 if plan == cap else None,
            physical_shortfall_kg=plan["supply_gap_kg"],
        )
    change = dict(expected_revision=g["revision"], budget_paise=700000)
    updated = successful(t.send(t.buyer, path, change, "PATCH"))
    expect(
        t.send(t.buyer, path, change, "PATCH").status == 409
        and updated["revision"] == g["revision"] + 1,
        "CAS failure",
    )
    recalculated = t.post(t.buyer, path + "/plan", {})
    expect(
        recalculated["selected"] == cap["selected"] and t.stock(t.lot) == t.before,
        "Recalculation changed inventory",
    )
    return observation(
        "recalculated_cost", 700000, recalculated["total_paise"], t.codes
    )


def farmer(t):
    ref = t.read(
        t.seller,
        f"/market/references?commodity_id={t.crop}&locality_id={t.s['locality_id']}",
    )
    expect(
        ref["kind"] == "UNAVAILABLE" and not ref["prices"], "Need an unpriced locality"
    )
    fields = dict(t.lot_fields(), declared_grade="Fixture A")
    draft = t.post(t.seller, "/seller/drafts", fields)
    path = f"/seller/drafts/{draft['id']}/publication-review"
    view = t.post(t.seller, path, {"expected_revision": draft["version"]})
    rejected = successful(t.decide(t.seller, view, decision="REJECT"))
    expect(
        rejected["recorded_action_outcome"]["status"] == "REJECTED", "Review executed"
    )
    after = next(
        x for x in t.read(t.seller, "/seller/drafts")["items"] if x["id"] == draft["id"]
    )
    expect(after["fields"] == draft["fields"], "Rejection changed draft")
    result = t.decide(
        t.seller, t.post(t.seller, path, {"expected_revision": after["version"]})
    )
    lid = successful(result)["recorded_action_outcome"]["listing_id"]
    listed = next(
        x for x in t.read(t.seller, "/seller/listings")["items"] if x["id"] == lid
    )
    for expense in (None, 0, 121, 800000):
        comp = t.post(
            t.seller,
            "/comparisons/seller",
            dict(
                qty_kg=300,
                rate_paise_per_kg=2500,
                expenses_paise=expense,
                alternative_rate_paise_per_kg=2490,
                alternative_expenses_paise=100,
            ),
        )
        check.assert_farmer_utility_and_publish_without_evidence(
            qty_kg=300,
            ask_rate_paise_per_kg=2500,
            entered_expenses_paise=expense,
            comparison_response=dict(
                comp,
                net_proceeds_paise=comp["net_paise"],
                expenses_known=comp["expenses_paise"] is not None,
            ),
            draft_version_before_reject=draft["version"],
            draft_version_after_reject=after["version"],
            publish_status_when_market_unavailable=result.status,
            listing_grade_info=listed,
        )
        expect(
            comp["adjusted_difference_paise"]
            == (None if expense is None else expense - 3100),
            "Seller cost comparison",
        )
    return observation(
        "farmer_chosen_rate", 2500, listed["ask_rate_paise_per_kg"], t.codes
    )


def quote(t):
    row = dict(
        supplier_label="Test A", qty_kg=130, rate_paise_per_kg=1089, divisible=True
    )
    batch = t.post(
        t.buyer,
        "/buyer/quotes",
        dict(
            commodity_id=t.crop,
            qty_kg=120,
            rows=[row, dict(row, supplier_label="Test B", rate_paise_per_kg=1)],
            budget_mode="UNLIMITED",
            allow_multiple=True,
        ),
    )
    path = "/buyer/quotes/" + batch["id"]
    confirmed, other = [x["id"] for x in batch["rows"]]
    expect(
        t.send(t.buyer, path + "/plan", {}).status == 409, "Unconfirmed quote planned"
    )
    updated = t.post(
        t.buyer,
        path + "/confirm",
        dict(row_ids=[confirmed], expected_version=batch["version"]),
    )
    plan = t.post(t.buyer, path + f"/plan?expected_version={updated['version']}", {})
    selected = [x["quote_id"] for x in plan["selected"]]
    expect(
        selected == [confirmed]
        and plan["total_paise"] == 130680
        and all("listing_id" not in x for x in plan["selected"]),
        "Quote mix",
    )
    expect(
        t.send(
            t.buyer,
            "/offers/standalone-review",
            dict(t.terms(confirmed), independent=True),
        ).status
        in (404, 409, 422),
        "Executable quote",
    )
    goal = t.goal(cap=6789314)
    clone = t.post(
        t.buyer,
        "/buyer/goals/" + goal["id"] + "/clone",
        dict(expected_revision=goal["revision"]),
    )
    expect(
        clone["budget_paise"] is None
        and clone["needed_by"] is None
        and clone["status"] == "DRAFT"
        and clone["progress"]["committed_qty_kg"] == 0,
        "Clone inherited authority",
    )
    view = t.post(
        t.buyer,
        "/buyer/demand-review",
        dict(
            commodity_id=t.crop,
            qty_kg=300,
            locality_scope={"mode": "ANY"},
            pickup_mode="BUYER_PICKUP",
            needed_by=t.pickup,
            expires_at=(t.ready - timedelta(days=1)).isoformat(),
        ),
    )
    did = t.approve(t.buyer, view)["demand_id"]
    public = next(
        r for r in t.read(t.seller, "/marketplace/demands")["items"] if r["id"] == did
    )
    opportunities = t.read(t.seller, "/seller/opportunities")["items"]
    expect(
        [x["id"] for x in opportunities].count(did) == 1,
        "Missing or multiplied opportunity",
    )
    check.assert_quotes_clone_and_demand_contracts(
        quote_plan_response=dict(plan, selected_quote_ids=selected),
        confirmed_quote_ids=[confirmed],
        unconfirmed_quote_ids=[other],
        cloned_goal_payload=clone,
        original_goal_id=goal["id"],
        public_demand_payload=public,
        private_canary=str(goal["budget_paise"]),
        farmer_opportunities_payload=opportunities,
        published_listing_ids=[
            x["id"] for x in t.read(t.seller, "/seller/listings")["items"]
        ],
    )
    return observation("private_comparison_cost", 130680, plan["total_paise"], t.codes)


def market(t):
    from pathlib import Path
    from datetime import date, datetime
    from unittest.mock import patch
    from verification.market.reader import load_snapshot
    from adapters import farmer_http
    from adapters.access import Sql, engine
    from adapters.identity_store import Directory
    from identity.contracts import Place
    from market.reference import summarize
    from fastapi.testclient import TestClient
    from bootstrap.app import app
    import os

    root = Path(__file__).resolve().parents[2] / "data/snapshots"
    snapshot = load_snapshot(root / "mandi-2026-11-29.jsonl.gz", root / "manifest.json")
    expect(
        snapshot.sha256_verified and snapshot.row_count_verified,
        "Snapshot failed integrity",
    )
    region = "Tamil Nadu"
    rows = [
        r
        for r in snapshot.rows
        if r["state"] == region
        and r["commodity"] == "Apple"
        and r["variety"] == "American"
        and r["grade"] == "Local"
    ]
    expect(len(rows) >= 3, "Missing frozen comparables")
    with engine.begin() as conn:
        u = Sql(conn)
        place = Directory(u).record(
            Place(
                pin="999997",
                office_name="Acceptance area",
                district="Fixture",
                state=region,
            ),
            "SYNTHETIC_FIXTURE",
        )
        crop = u.one("""SELECT c.id,v.id AS variety FROM commodities c JOIN varieties v ON v.commodity_id=c.id
                        WHERE c.canonical_name='Apple' AND v.name='American'""")
        now = u.one(
            "SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date AS day"
        )["day"]
    url = f"/api/v1/market/references?locality_id={place}&commodity_id={crop['id']}&variety_id={crop['variety']}&grade=Local"
    response = t.seller.request("GET", url)
    ref = successful(response)
    expect(
        ref["kind"] == "HISTORICAL"
        and ref["geographic_scope"] == "STATE"
        and ref["sample_count"] == len(rows)
        and not ref["truncated"]
        and ref["median_paise_per_kg"] is not None,
        "Missing historical state-level aggregate",
    )
    expect(
        all(
            r["source_uri"]
            and r["source_record_key"]
            and r["retrieved_at"]
            and r["original_unit"] == "INR/quintal"
            and r["observed_on"] == ref["observed_on"]
            and r["grade"] == "Local"
            and r["variety"] == "American"
            for r in ref["prices"]
        ),
        "Observation provenance missing",
    )
    primary = ref["prices"][0]
    check.assert_market_application_contract(
        market_ref_payload=dict(
            ref,
            source_ref=primary["source_uri"],
            retrieved_at=primary["retrieved_at"],
            median_modal_paise_per_kg=ref["median_paise_per_kg"],
        ),
        rows_for_reference_check=rows,
        commodity="Apple",
        variety="American",
        grade="Local",
        reference_date=now,
    )
    samples = [
        dict(x, observed_on=date.fromisoformat(x["observed_on"])) for x in ref["prices"]
    ]
    expect(
        summarize(samples[:2] * 2, now, 3, 30)["median_paise_per_kg"] is None,
        "Sparse history gave a median",
    )
    old = summarize(samples, samples[0]["observed_on"] + timedelta(days=31), 3, 30)
    expect(old["kind"] == "UNAVAILABLE" and not old["prices"], "Stale cache reused")

    async def timeout(*args):
        raise TimeoutError

    async def empty(*args):
        return []

    with TestClient(
        app, base_url="http://127.0.0.1", cookies={"mv_session": local_app(t)}
    ) as client:
        for transport, reason in [(timeout, "UNAVAILABLE"), (empty, "NO_REPORTS")]:
            with (
                patch.dict(os.environ, MARKET_LIVE="1"),
                patch.object(farmer_http, "_attempts", {}),
                patch.object(farmer_http.AgmarknetOfficial, "fetch", transport),
            ):
                fallback = client.get(url).json()
                expect(
                    fallback["refresh"] == reason
                    and fallback["kind"] == "HISTORICAL"
                    and fallback["prices"] == ref["prices"],
                    "Upstream failure corrupted cached rows",
                )
    aggregate = observation(
        "snapshot_matches", len(rows), len(ref["prices"]), [response.status]
    )
    stored = snapshot_rows(t, snapshot, datetime.fromisoformat(snapshot.manifest.retrieved_at))
    stored["observed_assertions"].extend(aggregate["observed_assertions"])
    stored["http_outcomes"] = [response.status]
    return aggregate, stored


def run(driver, recorder, ids):
    from .config import BlockedExternalDependency

    try:
        t = Trade(driver)
        local_app(t)
    except Exception as exc:
        for cid in ids:
            recorder.record_case(
                cid,
                "NOT_RUN" if isinstance(exc, BlockedExternalDependency) else "FAIL",
                error=type(exc).__name__,
            )
        return recorder.summarize()
    # Run supplier-restricted golden cases before adding a second matching lot for opportunities.
    for indices, test in [
        ((1, 7), allocator),
        ((2,), recovery),
        ((0,), farmer),
        ((3,), quote),
        ((4, 8), market),
        ((5,), bounds),
        ((6,), conversions),
    ]:
        t.codes.clear()
        try:
            outcome = test(t)
            measurements = outcome if isinstance(outcome, tuple) else (outcome,)
            expect(len(measurements) == len(indices), "Missing application measurement")
        except Exception as exc:
            unavailable = isinstance(exc, BlockedExternalDependency)
            for index in indices:
                recorder.record_case(ids[index], "NOT_RUN" if unavailable else "FAIL", error=type(exc).__name__)
        else:
            for index, result in zip(indices, measurements, strict=True):
                recorder.record_case(ids[index], "PASS", **result)
    return recorder.summarize()
