"""Local Node Playwright contract probes for the two-party commercial path."""

import base64
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency
from verification.integration.live_ops import checkout
from verification.integration.live_identity import observation
from .e2e_driver import (
    assert_u02_my_plan_advisory_and_review_dialog,
    assert_u03_orders_committed_receipts_only,
)


def measure(config, url, recorder):
    if (
        not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", url)
        or not config.expected_revision
    ):
        raise BlockedExternalDependency(
            "BROWSER", "Require a loopback disposable browser server"
        )
    target = replace(config, base_url=url)
    target.require_mutation_allowed()
    identity = UserSessionClient(target, label="browser").verify_target_identity()
    recorder.application_service = identity.get("service") or identity["app"]
    root = Path(__file__).resolve().parents[2]
    checkout(root, config.expected_revision)
    web = root / "frontend"
    binary = web / "node_modules/.bin/playwright"
    if not binary.is_file():
        raise BlockedExternalDependency("BROWSER", "Requires locked Playwright")
    env = {
        k: os.environ[k]
        for k in ("PATH", "HOME", "CHROMIUM_PATH", "XDG_RUNTIME_DIR")
        if k in os.environ
    }
    with TemporaryDirectory() as out:
        report = subprocess.run(
            [
                str(binary),
                "test",
                "--config",
                "playwright.c1.config.ts",
                "c1-buyer.spec.ts",
                "--reporter=json",
                "--output",
                out,
            ],
            cwd=web,
            env=dict(env, BASE_URL=url),
            capture_output=True,
            check=True,
            timeout=90,
        )
    return extract(json.loads(report.stdout))


def extract(report):
    (result,) = report["suites"][0]["specs"][0]["tests"][0]["results"]
    if result["status"] != "passed" or report["stats"]["expected"] != 1:
        raise AssertionError("Two-role journey did not pass")
    (attachment,) = [
        item
        for item in result["attachments"]
        if item["name"] == "commercial-observations"
    ]
    return json.loads(base64.b64decode(attachment["body"], validate=True))


def plan(data):
    assert_u02_my_plan_advisory_and_review_dialog(
        plan_payload=data["plan"],
        backend_totals_matched=data["planTotal"] == 36387
        and data["plan"]["shortfall_kg"] == 25,
        stock_reserved=data["stockBefore"] != 39,
        traditional_checkout_present=data["checkout"] > 0,
        review_dialog_partial_consent_distinct=data["offersAfterConsent"] == 0
        and data["offersAfterSubmit"] == 1,
        review_dialog_manual_fallback_preserved_context=data["manualQty"] == 20,
    )
    return observation("plan_paise", 36387, data["planTotal"], [])


def receipts(data):
    assert_u03_orders_committed_receipts_only(
        orders_items=data["orders"],
        buyer_receipt=data["buyer"],
        seller_receipt=data["seller"],
        buyer_private_progress_exposed_to_seller=data["privateLeak"],
    )
    return observation(
        "agreed_kg",
        data["buyer"]["qty_kg"],
        data["stockBefore"] - data["stockAfter"],
        [],
    )


def run(config, recorder, ids, url):
    try:
        data = measure(config, url, recorder)
    except Exception as exc:
        for cid in ids:
            skipped = cid not in {"U02", "U03"} or isinstance(
                exc, BlockedExternalDependency
            )
            recorder.record_case(
                cid, "NOT_RUN" if skipped else "FAIL", error=type(exc).__name__
            )
        return recorder.summarize()
    for cid in ids:
        probe = {"U02": plan, "U03": receipts}.get(cid)
        if not probe:
            recorder.record_case(
                cid, "NOT_RUN", error="Additional browser evidence required"
            )
            continue
        try:
            measured = probe(data)
        except Exception as exc:
            recorder.record_case(cid, "FAIL", error=type(exc).__name__)
        else:
            recorder.record_case(cid, "PASS", **measured)
    return recorder.summarize()
