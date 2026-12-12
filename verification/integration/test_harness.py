"""Harness tests against local test doubles (NOT C1 application verification)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from verification.integration.api_client import UserSessionClient
from verification.integration.config import (
    BlockedExternalDependency,
    HarnessConfigError,
    TargetConfig,
)
from verification.integration.evidence import (
    EXIT_BLOCKED,
    EXIT_FAIL,
    EXIT_PASS,
    SuiteRunRecorder,
    check_canary_absent,
    sanitize_evidence_payload,
)
from verification.integration.pg_harness import Postgres16Harness, run_barrier_threads


class _FakeC1Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def do_GET(self):  # noqa: N802
        if self.path == "/api/v1/health/live":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "mv_session=sess1; Path=/; HttpOnly; SameSite=Lax")
            self.send_header("X-CSRF-Token", "csrf_tok_123")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "service": "mandivoice", "environment": "test", "revision": "rev_abc"}).encode("utf-8"))
            return
        if self.path == "/api/v1/redirect_external":
            self.send_response(302)
            self.send_header("Location", "https://evil.example.com/steal")
            self.end_headers()
            return
        if self.path == "/api/v1/redirect_port":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:9999/api/v1/me")
            self.end_headers()
            return
        if self.path == "/api/v1/redirect_local":
            self.send_response(302)
            self.send_header("Location", "/api/v1/me")
            self.end_headers()
            return
        if self.path == "/api/v1/health/norev":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
            return
        if self.path == "/api/v1/me":
            cookie = self.headers.get("Cookie", "")
            if "mv_session=sess1" not in cookie:
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b'{"code":"UNAUTHORIZED"}')
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"role": "SELLER"}).encode("utf-8"))
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):  # noqa: N802
        cl = int(self.headers.get("Content-Length", "0") or "0")
        if cl > 0:
            self.rfile.read(cl)
        if self.path == "/api/v1/proposals/p1/decision":
            csrf = self.headers.get("X-CSRF-Token", "")
            idem = self.headers.get("Idempotency-Key", "")
            if csrf != "csrf_tok_123" or not idem:
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b'{"code":"FORBIDDEN"}')
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"recorded_action_outcome": "PENDING_OTHER_PARTY"}).encode("utf-8"))
            return
        self.send_response(404)
        self.end_headers()


class AcceptanceHarnessTests(unittest.TestCase):
    def test_config_rejects_remote_target_sqlite_and_non_disposable_db(self) -> None:
        with self.assertRaises(HarnessConfigError):
            TargetConfig(base_url="https://prod.example.com")
        with self.assertRaises(HarnessConfigError):
            TargetConfig(pg_dsn="sqlite:///tmp/local.db", disposable_env_confirmed=True)
        with self.assertRaises(HarnessConfigError):
            TargetConfig(pg_dsn="postgresql://user:pass@localhost:5432/production_db", disposable_env_confirmed=False)

        cfg = TargetConfig(base_url="http://127.0.0.1:8000", disposable_env_confirmed=False)
        with self.assertRaises(BlockedExternalDependency):
            cfg.require_api_target()

        cfg_readonly = TargetConfig(
            base_url="http://127.0.0.1:8000",
            disposable_env_confirmed=True,
            allow_mutation_tests=False,
        )
        with self.assertRaises(BlockedExternalDependency):
            cfg_readonly.require_mutation_allowed()

    def test_api_client_cookie_csrf_and_revision_check_against_local_double(self) -> None:
        srv = HTTPServer(("127.0.0.1", 0), _FakeC1Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        port = srv.server_address[1]
        try:
            cfg = TargetConfig(
                base_url=f"http://127.0.0.1:{port}",
                expected_revision="rev_abc",
                disposable_env_confirmed=True,
                allow_mutation_tests=True,
            )
            c1 = UserSessionClient(cfg, label="seller1")
            c2 = UserSessionClient(cfg, label="buyer1")

            ident = c1.verify_target_identity()
            self.assertEqual(ident["revision"], "rev_abc")
            self.assertEqual(c1.me().status, 200)
            # Isolated cookie jar: c2 did NOT log in / get cookie
            self.assertEqual(c2.me().status, 401)
            dec = c1.decide_proposal("p1", decision="APPROVE", expected_hash="h1")
            self.assertEqual(dec.status, 200)

            bad_rev_cfg = TargetConfig(
                base_url=f"http://127.0.0.1:{port}",
                expected_revision="wrong_rev",
                disposable_env_confirmed=True,
            )
            with self.assertRaises(BlockedExternalDependency):
                UserSessionClient(bad_rev_cfg).verify_target_identity()

            # Full-origin redirect checks (T10): external, same-host different port, HTTPS->HTTP downgrade, unsupported method
            from verification.integration.api_client import _SafeRedirectHandler
            cfg_allow_redir = TargetConfig(
                base_url=f"http://127.0.0.1:{port}",
                disposable_env_confirmed=True,
                allow_http_redirects=True,
            )
            with self.assertRaises(HarnessConfigError):
                c1.request("GET", "/api/v1/redirect_external")
            with self.assertRaises(HarnessConfigError):
                UserSessionClient(cfg_allow_redir).request("GET", "/api/v1/redirect_port")
            with self.assertRaises(BlockedExternalDependency):
                c1.request("GET", "/api/v1/redirect_local")
            with self.assertRaises(HarnessConfigError):
                c1.request("TRACE", "/api/v1/me")

            https_cfg = TargetConfig(base_url="https://127.0.0.1:8443", disposable_env_confirmed=True, allow_http_redirects=True)
            redir = _SafeRedirectHandler(https_cfg)
            dummy_req = type("Req", (), {"full_url": "https://127.0.0.1:8443/api/v1/me"})()
            with self.assertRaises(HarnessConfigError):
                redir.redirect_request(dummy_req, None, 302, "Found", {}, "http://127.0.0.1:8443/api/v1/me")

            # Strict T07 positive target identity checks: missing service, wrong service, missing disposable evidence, prod env, missing rev
            ro_cfg = TargetConfig(
                base_url=f"http://127.0.0.1:{port}",
                disposable_env_confirmed=True,
                allow_mutation_tests=False,
            )
            with self.assertRaises(BlockedExternalDependency):
                UserSessionClient(ro_cfg).request("POST", "/api/v1/proposals/p1/decision", json_body={})

            for bad_payload, exc_cls in (
                ({"status": "ok", "environment": "production", "service": "mandivoice", "revision": "rev_abc"}, HarnessConfigError),
                ({"status": "ok", "environment": "test", "revision": "rev_abc"}, BlockedExternalDependency),  # missing service
                ({"status": "ok", "environment": "test", "service": "other_app", "revision": "rev_abc"}, BlockedExternalDependency),  # wrong service
                ({"status": "ok", "service": "mandivoice", "revision": "rev_abc"}, BlockedExternalDependency),  # missing disposable evidence
                ({"status": "ok", "environment": "test", "service": "mandivoice"}, BlockedExternalDependency),  # missing revision
            ):
                with patch.object(
                    UserSessionClient,
                    "request",
                    return_value=type("R", (), {"status": 200, "json_data": bad_payload})(),
                ):
                    with self.assertRaises(exc_cls):
                        UserSessionClient(cfg).verify_target_identity()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_pg16_harness_rejects_old_pg_version_and_runs_barrier_threads(self) -> None:
        cfg = TargetConfig(pg_dsn="postgresql://postgres:x@127.0.0.1:5432/test_db", disposable_env_confirmed=True)
        pg = Postgres16Harness(cfg)
        with patch.object(pg, "scalar_query", return_value="15.4"):
            with self.assertRaises(BlockedExternalDependency):
                pg.ensure_ready()
        with patch.object(pg, "scalar_query", return_value="16.3"):
            self.assertEqual(pg.ensure_ready(), "16.3")

        from verification.integration.pg_harness import ConcurrencyExecutionError, assert_all_workers_finished
        import time as _time

        out = run_barrier_threads([lambda: "A", lambda: 1 / 0])
        self.assertTrue(out[0]["ok"])
        self.assertFalse(out[0]["unfinished"])
        self.assertFalse(out[1]["ok"])
        self.assertEqual(out[1]["error_type"], "ZeroDivisionError")
        assert_all_workers_finished(out)

        # Unfinished worker detection and worker bound cap
        with self.assertRaises(HarnessConfigError):
            run_barrier_threads([lambda: 1] * 17)
        hung = run_barrier_threads([lambda: "fast", lambda: _time.sleep(0.5)], worker_timeout_s=0.05)
        self.assertTrue(any(item["unfinished"] for item in hung))
        with self.assertRaises(ConcurrencyExecutionError):
            assert_all_workers_finished(hung)

    def test_evidence_redaction_canary_and_exit_codes(self) -> None:
        canary = "13987654"
        safe = sanitize_evidence_payload(
            {
                "password": "p1",
                "authorization": "Bearer xyz123",
                "note": f"seen {canary} and postgresql://u:p@host/db",
            },
            canary_values=(canary,),
        )
        serialized = json.dumps(safe)
        self.assertNotIn("p1", serialized)
        self.assertNotIn("xyz123", serialized)
        self.assertNotIn(canary, serialized)
        self.assertNotIn("postgresql://", serialized)

        chk_ok = check_canary_absent([{"demand": "500kg onion"}], canary)
        self.assertTrue(chk_ok["canary_absent"])
        chk_leak = check_canary_absent([{"seller_err": f"exceeds {canary}"}], canary)
        self.assertFalse(chk_leak["canary_absent"])
        self.assertEqual(chk_leak["leaked_channel_indices"], [0])

        valid_obs = [{"assertion_id": "status_match", "expected": 200, "observed": 200, "passed": True}]
        with tempfile.TemporaryDirectory() as td:
            rec_pass = SuiteRunRecorder("s1", "HARNESS", "r1", expected_case_ids=("C1",), canary_values=(canary,), runs_dir=Path(td))
            with self.assertRaises(ValueError):
                # PASS without assertions or observed_assertions must fail!
                rec_pass.record_case("C1", "PASS", assertions=())
            with self.assertRaises(ValueError):
                # PASS with ONLY generic prose assertion description (no structured observed_assertions) must fail!
                rec_pass.record_case("C1", "PASS", assertions=("check succeeded",))
            with self.assertRaises(ValueError):
                # PASS with contradictory observed_assertion (expected=200, observed=409, passed=True) must fail!
                rec_pass.record_case(
                    "C1",
                    "PASS",
                    observed_assertions=[{"assertion_id": "x", "expected": 200, "observed": 409, "passed": True}],
                )
            with self.assertRaises(ValueError):
                # PASS with generic prose expected/observed must fail!
                rec_pass.record_case(
                    "C1",
                    "PASS",
                    observed_assertions=[{"assertion_id": "x", "expected": "ok", "observed": "ok", "passed": True}],
                )
            rec_pass.record_case(
                "C1",
                "PASS",
                assertions=("HTTP status 200 verified",),
                observed_assertions=[
                    {
                        "assertion_id": "http_and_redaction",
                        "expected": {"status": 200, "budget": f"hidden {canary}"},
                        "observed": {"status": 200, "budget": f"hidden {canary}"},
                        "passed": True,
                    }
                ],
                evidence_ref="runs/r1/s1.json",
            )
            with self.assertRaises(ValueError):
                # Duplicate case_id rejected!
                rec_pass.record_case("C1", "PASS", assertions=("dup",), observed_assertions=valid_obs)
            _, sum_p, ec_p = rec_pass.write_artifacts()
            self.assertEqual(ec_p, EXIT_PASS)
            self.assertEqual(sum_p["overall_status"], "PASS")
            self.assertTrue(sum_p["coverage_complete"])
            self.assertNotIn(canary, json.dumps(sum_p))

            # Commercial COMP-* PASS without before_state/after_state rejected (T09)!
            rec_comp = SuiteRunRecorder("sc", "COMMERCE", "rc", expected_case_ids=("COMP-01",), runs_dir=Path(td))
            with self.assertRaises(ValueError):
                rec_comp.record_case("COMP-01", "PASS", observed_assertions=valid_obs)

            # Incomplete coverage against expected_case_ids cannot return EXIT_PASS!
            rec_inc = SuiteRunRecorder("s_inc", "HARNESS", "r_inc", expected_case_ids=("C1", "C2"), runs_dir=Path(td))
            rec_inc.record_case("C1", "PASS", assertions=("http 200",), observed_assertions=valid_obs)
            _, sum_inc, ec_inc = rec_inc.write_artifacts()
            self.assertEqual(ec_inc, EXIT_BLOCKED)
            self.assertFalse(sum_inc["coverage_complete"])
            self.assertEqual(sum_inc["missing_case_ids"], ["C2"])

            rec_blk = SuiteRunRecorder("s2", "HARNESS", "r2", runs_dir=Path(td))
            rec_blk.record_case("C1", "NOT_RUN")
            _, sum_b, ec_b = rec_blk.write_artifacts()
            self.assertEqual(ec_b, EXIT_BLOCKED)
            self.assertEqual(sum_b["overall_status"], "NOT_RUN")

            rec_fail = SuiteRunRecorder("s3", "HARNESS", "r3", runs_dir=Path(td))
            rec_fail.record_case("C1", "FAIL")
            _, sum_f, ec_f = rec_fail.write_artifacts()
            self.assertEqual(ec_f, EXIT_FAIL)
            self.assertEqual(sum_f["overall_status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
