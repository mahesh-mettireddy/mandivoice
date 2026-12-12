"""Positive & negative contract tests for Compose/Docker Audit, PG16 Restore, and Bounded Load (B7)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from verification.integration.config import HarnessConfigError, TargetConfig
from verification.integration.evidence import EXIT_BLOCKED
from verification.integration.ops_security_load_suite import (
    OpsContractViolation,
    assert_backup_restore_and_readiness,
    assert_local_same_origin_demo_deployment,
    assert_p01_google_only_dependencies,
    assert_p03_core_resilience_under_ai_and_network_outage,
    audit_deployment_and_docker_contracts,
    run_bounded_local_load,
    run_ops_security_load_suite,
)


class OpsResilienceAndLoadTests(unittest.TestCase):
    def test_offline_suite_fails_closed(self) -> None:
        summary, ec = run_ops_security_load_suite(TargetConfig())
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["counts"]["not_run"], 3)

    def test_ops01_compose_dockerfile_and_dockerignore_audit_positive_and_negative(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Missing files -> BLOCKED cleanly
            blk = audit_deployment_and_docker_contracts(root)
            self.assertEqual(blk["status"], "BLOCKED")

            # Clean C14-compliant files -> PASS
            (root / ".dockerignore").write_text(".env\ndeployment.env\n*.pem\n*.key\n", encoding="utf-8")
            (root / "docker-compose.yml").write_text("services:\n  db:\n    image: postgres:16\n  migrate:\n    command: alembic upgrade head\n", encoding="utf-8")
            (root / "Dockerfile").write_text("FROM python:3.11-slim\nUSER appuser\n", encoding="utf-8")
            (root / ".env.example").write_text("DEMO_ACCOUNTS_ENABLED=false\nADMIN_PASSWORD=<injected>\n", encoding="utf-8")
            ok = audit_deployment_and_docker_contracts(root)
            self.assertEqual(ok["status"], "PASS")

            # Bad .env.example / missing non-root / missing .dockerignore entries -> FAIL
            (root / ".env.example").write_text("DEMO_ACCOUNTS_ENABLED=true\nADMIN_PASSWORD=admin123\n", encoding="utf-8")
            (root / ".dockerignore").write_text(".env\n", encoding="utf-8")
            bad = audit_deployment_and_docker_contracts(root)
            self.assertEqual(bad["status"], "FAIL")
            self.assertGreaterEqual(len(bad["issues"]), 3)

            # Commented instructions, USER root, and !.env negations must NEVER pass!
            (root / ".dockerignore").write_text(".env\n!.env\ndeployment.env\n*.pem\n*.key\n", encoding="utf-8")
            (root / "docker-compose.yml").write_text("# image: postgres:16\n# migrate alembic\nservices:\n  db:\n    image: postgres:15\n", encoding="utf-8")
            (root / "Dockerfile").write_text("FROM python:3.11-slim\n# USER appuser\nUSER root\n", encoding="utf-8")
            (root / ".env.example").write_text("DEMO_ACCOUNTS_ENABLED=false\n", encoding="utf-8")
            sneaky_bad = audit_deployment_and_docker_contracts(root)
            self.assertEqual(sneaky_bad["status"], "FAIL")
            self.assertFalse(sneaky_bad["has_pg16"])
            self.assertFalse(sneaky_bad["has_migrate_owner"])
            self.assertFalse(sneaky_bad["has_non_root_docker_user"])
            self.assertGreaterEqual(len(sneaky_bad["issues"]), 4)

    def test_ops02_restore_idempotency_and_readiness_separation(self) -> None:
        assert_backup_restore_and_readiness(
            agreements_before=3,
            agreements_after_restore=3,
            ledger_sum_before_paise=750_000,
            ledger_sum_after_restore_paise=750_000,
            repeat_upgrade_head_exit_code=0,
            ready_status_when_db_down=503,
            ready_status_when_optional_ai_down=200,
        )
        with self.assertRaises(OpsContractViolation):
            assert_backup_restore_and_readiness(
                agreements_before=3,
                agreements_after_restore=2,  # data lost on restore!
                ledger_sum_before_paise=750_000,
                ledger_sum_after_restore_paise=750_000,
                repeat_upgrade_head_exit_code=0,
                ready_status_when_db_down=503,
                ready_status_when_optional_ai_down=200,
            )
        with self.assertRaises(OpsContractViolation):
            assert_backup_restore_and_readiness(
                agreements_before=3,
                agreements_after_restore=3,
                ledger_sum_before_paise=750_000,
                ledger_sum_after_restore_paise=750_000,
                repeat_upgrade_head_exit_code=0,
                ready_status_when_db_down=200,  # failed to fail closed!
                ready_status_when_optional_ai_down=200,
            )

    def test_ops03_bounded_local_load_harness_bounds_and_metrics(self) -> None:
        with self.assertRaises(HarnessConfigError):
            run_bounded_local_load(lambda i: (True, None), concurrency=99, total_requests=10)
        with self.assertRaises(HarnessConfigError):
            run_bounded_local_load(lambda i: (True, None), concurrency=2, total_requests=5000)

        res = run_bounded_local_load(
            lambda i: (False, "HTTP_409") if i == 3 else (True, None),
            concurrency=4,
            total_requests=12,
            environment_label="harness_test_double",
        )
        self.assertEqual(res["sample_count"], 12)
        self.assertEqual(res["success_count"], 11)
        self.assertEqual(res["error_count"], 1)
        self.assertEqual(res["error_categories"]["HTTP_409"], 1)
        self.assertFalse(res["latency_ms"]["p95_inferred_from_median"])

    def test_t15_p01_google_only_dependencies_and_p03_outage_resilience(self) -> None:
        assert_p01_google_only_dependencies(
            active_dependencies=["fastapi", "google-genai", "google-cloud-speech", "google-cloud-texttospeech", "psycopg"],
            active_env_keys=["APP_ENV", "GOOGLE_CLOUD_PROJECT", "LLM_MODEL", "STT_MODEL", "TTS_VOICES_JSON"],
            active_adapter_names=["GoogleGenAILLMAdapter", "GoogleSTTAdapter", "GoogleTTSAdapter"],
        )
        for bad_args in (
            (["fastapi", "boto3"], ["APP_ENV"], ["GoogleGenAILLMAdapter"]),
            (["fastapi"], ["APP_ENV", "WISPR_API_KEY"], ["GoogleGenAILLMAdapter"]),
            (["fastapi"], ["APP_ENV"], ["BedrockLLMAdapter"]),
            (["fastapi", "langsmith"], ["APP_ENV"], ["GoogleGenAILLMAdapter"]),
        ):
            with self.assertRaises(OpsContractViolation):
                assert_p01_google_only_dependencies(*bad_args)

        assert_p03_core_resilience_under_ai_and_network_outage(
            ai_outage_ready_status=200,
            ai_outage_manual_commerce_statuses=[200, 201, 200],
            ai_outage_market_cache_labeled_historical_or_unavailable=True,
            ai_outage_fabricated_ai_or_price_emitted=False,
            db_outage_ready_status=503,
            db_outage_write_status=503,
        )
        with self.assertRaises(OpsContractViolation):
            assert_p03_core_resilience_under_ai_and_network_outage(
                ai_outage_ready_status=503,
                ai_outage_manual_commerce_statuses=[200],
                ai_outage_market_cache_labeled_historical_or_unavailable=True,
                ai_outage_fabricated_ai_or_price_emitted=False,
                db_outage_ready_status=503,
                db_outage_write_status=503,
            )

    def test_t17_local_pg16_same_origin_demo_separation_from_cloud(self) -> None:
        assert_local_same_origin_demo_deployment(
            selected_target="LOCAL_PG16_SAME_ORIGIN",
            pg_major_version=16,
            sqlite_used=False,
            single_origin_fastapi_serves_vite=True,
            two_independent_profiles_verified=True,
            docker_mandatory_for_local_demo=False,
            claims_local_is_offline_ai=False,
            cloud_deployment_status="NOT_RUN",
        )
        for bad_kw in (
            {"sqlite_used": True},
            {"claims_local_is_offline_ai": True},
            {"cloud_deployment_status": "PASS"},
        ):
            kw = {
                "selected_target": "LOCAL_PG16_SAME_ORIGIN",
                "pg_major_version": 16,
                "sqlite_used": False,
                "single_origin_fastapi_serves_vite": True,
                "two_independent_profiles_verified": True,
                "cloud_deployment_status": "NOT_RUN",
            }
            kw.update(bad_kw)
            with self.assertRaises(OpsContractViolation):
                assert_local_same_origin_demo_deployment(**kw)


if __name__ == "__main__":
    unittest.main()
