"""Positive & negative contract tests for Identity, Privacy Canary, RBAC, and C11 OpenAPI."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from verification.integration.auth_api_suite import (
    C11_REQUIRED_ROUTE_PREFIXES,
    AuthPrivacyContractViolation,
    assert_c11_openapi_and_pagination,
    assert_cross_account_and_admin_rbac,
    assert_private_budget_canary_absent,
    assert_registration_and_role_immutability,
    assert_session_csrf_and_revocation,
    assert_tool_allowlist_and_injection_safe,
    run_auth_privacy_suite,
)
from verification.integration.config import TargetConfig
from verification.integration.evidence import EXIT_BLOCKED, EXIT_PASS


class _MiniOpenApiDouble(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def do_GET(self):  # noqa: N802
        if self.path == "/api/v1/health/live":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
            return
        if self.path == "/openapi.json":
            paths = {p if not p.endswith("/") else f"{p}{{id}}": {"get": {}} for p in C11_REQUIRED_ROUTE_PREFIXES}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"paths": paths}).encode("utf-8"))
            return
        if self.path == "/api/v1/marketplace/listings?limit=101":
            self.send_response(422)
            self.end_headers()
            self.wfile.write(b'{"code":"LIMIT_EXCEEDED"}')
            return
        if self.path == "/api/v1/marketplace/listings?limit=999":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"items": [{"id": i} for i in range(105)]}).encode("utf-8"))
            return
        self.send_response(404)
        self.end_headers()


class AuthPrivacyContractTests(unittest.TestCase):
    def test_offline_suite_fails_closed_when_c1_absent(self) -> None:
        summary, ec = run_auth_privacy_suite(TargetConfig())
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["overall_status"], "NOT_RUN")
        self.assertEqual(summary["counts"]["not_run"], 6)

    def test_auth01_02_03_registration_csrf_and_rbac_controls(self) -> None:
        assert_registration_and_role_immutability(403, {"user_id": "u1", "role": "BUYER"}, 403, "BUYER", "BUYER")
        with self.assertRaises(AuthPrivacyContractViolation):
            assert_registration_and_role_immutability(201, {"user_id": "u1", "role": "ADMIN"}, 403, "BUYER", "BUYER")

        assert_session_csrf_and_revocation(403, 401, "mv_session=x; HttpOnly; SameSite=Lax; Path=/")
        with self.assertRaises(AuthPrivacyContractViolation):
            assert_session_csrf_and_revocation(200, 401, "mv_session=x; HttpOnly; SameSite=Lax")
        with self.assertRaises(AuthPrivacyContractViolation):
            assert_session_csrf_and_revocation(403, 401, "mv_session=x; Path=/")  # missing HttpOnly/SameSite

        assert_cross_account_and_admin_rbac([404, 404], 403, 403, ['{"code":"NOT_FOUND"}'])
        with self.assertRaises(AuthPrivacyContractViolation):
            # Mixed 403/404 reveals object existence oracle!
            assert_cross_account_and_admin_rbac([403, 404], 403, 403)
        with self.assertRaises(AuthPrivacyContractViolation):
            assert_cross_account_and_admin_rbac([404], 200, 403)  # customer reached /admin/stats

    def test_auth04_05_06_canary_injection_tool_allowlist_and_openapi(self) -> None:
        canary = "99887766"
        res = assert_private_budget_canary_absent(
            canary_value=canary,
            demands_payload={"items": [{"qty_kg": 500}]},
            marketplace_listings_payload={"items": []},
            seller_offers_payload={"items": [{"qty_kg": 300}]},
            seller_errors_payload={"code": "CONFLICT"},
            seller_activity_payload=[],
            admin_stats_payload={"active_listings": 1},
            logs_or_traces_payload={"span": "ok"},
        )
        self.assertTrue(res["canary_absent"])
        self.assertTrue(res["logs_channel_checked"])

        with self.assertRaises(AuthPrivacyContractViolation):
            assert_private_budget_canary_absent(
                canary_value=canary,
                demands_payload={},
                marketplace_listings_payload={},
                seller_offers_payload={},
                seller_errors_payload={"detail": f"exceeds cap {canary}"},
                seller_activity_payload=[],
                admin_stats_payload={},
            )

        assert_tool_allowlist_and_injection_safe("SELLER", ["market_reference", "seller_draft_patch"], 0)
        with self.assertRaises(AuthPrivacyContractViolation):
            assert_tool_allowlist_and_injection_safe("SELLER", ["decide_human"], 0)
        with self.assertRaises(AuthPrivacyContractViolation):
            assert_tool_allowlist_and_injection_safe("BUYER", ["seller_draft_patch"], 0)  # wrong role tool!

        srv = HTTPServer(("127.0.0.1", 0), _MiniOpenApiDouble)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            cfg = TargetConfig(
                base_url=f"http://127.0.0.1:{srv.server_address[1]}",
                disposable_env_confirmed=True,
                allow_mutation_tests=True,
            )
            # Without pagination probe HTTP execution, OBL_AUTH_06 must stay NOT_RUN (no hardcoded 422/0!)
            summary_no_probe, _ = run_auth_privacy_suite(cfg)
            auth6_np = next(c for c in summary_no_probe["cases"] if c["case_id"] == "OBL_AUTH_06")
            self.assertEqual(auth6_np["status"], "NOT_RUN")

            # With actual HTTP limit=101 -> 422 observation, OBL_AUTH_06 passes
            summary_ok, _ = run_auth_privacy_suite(cfg, pagination_probe_path="/api/v1/marketplace/listings?limit=101")
            auth6_ok = next(c for c in summary_ok["cases"] if c["case_id"] == "OBL_AUTH_06")
            self.assertEqual(auth6_ok["status"], "PASS")

            # With over-limit HTTP returning 105 items -> FAIL
            summary_bad, _ = run_auth_privacy_suite(cfg, pagination_probe_path="/api/v1/marketplace/listings?limit=999")
            auth6_bad = next(c for c in summary_bad["cases"] if c["case_id"] == "OBL_AUTH_06")
            self.assertEqual(auth6_bad["status"], "FAIL")

            with self.assertRaises(AuthPrivacyContractViolation):
                assert_c11_openapi_and_pagination({"paths": {"/api/v1/health/live": {}}}, 422, 0)
            with self.assertRaises(AuthPrivacyContractViolation):
                assert_c11_openapi_and_pagination({"paths": {p: {} for p in C11_REQUIRED_ROUTE_PREFIXES}}, None, None)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
