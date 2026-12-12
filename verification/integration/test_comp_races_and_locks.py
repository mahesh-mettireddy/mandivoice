"""Assertion-contract & blocked-dependency tests for C15 COMP-01..COMP-20 and DB-SCHEMA."""

from __future__ import annotations

import unittest

from verification.integration.c1_commercial_driver import COMP_CASE_IDS, C1CommercialDriver
from verification.integration.comp_assertions import (
    CommercialInvariantViolation,
    assert_comp_01_stock_race,
    assert_comp_02_goal_cap_race,
    assert_comp_03_bilateral_approvals,
    assert_comp_04_idempotency_replay,
    assert_comp_05_close_vs_commit,
    assert_comp_06_goal_revision_vs_approval,
    assert_comp_07_counteroffer_vs_approval,
    assert_comp_08_post_lock_expiry,
    assert_comp_09_prepare_during_closure,
    assert_comp_10_offer_or_consent_vs_closure,
    assert_comp_11_lost_response_reconciliation,
    assert_comp_12_partial_consent_race_and_counteroffer,
    assert_comp_13_invalid_decisions_and_voice_only,
    assert_comp_14_rollback_atomicity,
    assert_comp_15_restart_persistence,
    assert_comp_16_wishu_generation_cancel_cas,
    assert_comp_17_lock_order_and_retry,
    assert_comp_18_expiry_renew_replace_sold_out,
    assert_comp_19_goalless_and_no_payment_delivery,
    assert_comp_20_frozen_golden_partial_agreement,
)
from verification.integration.config import TargetConfig
from verification.integration.evidence import EXIT_BLOCKED
from verification.integration.pg_harness import Postgres16Harness


class CommercialConcurrencyAssertionTests(unittest.TestCase):
    def test_live_driver_fails_closed_when_c1_or_pg16_absent(self) -> None:
        from unittest.mock import patch
        from verification.integration.c1_commercial_driver import REQUIRED_C05_TABLES
        from verification.integration.config import BlockedExternalDependency

        self.assertIn("commodity_aliases", REQUIRED_C05_TABLES)
        self.assertEqual(len(REQUIRED_C05_TABLES), 26)

        cfg = TargetConfig()
        driver = C1CommercialDriver(config=cfg, pg=Postgres16Harness(cfg))
        summary, ec = driver.run_live_suite()
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["overall_status"], "NOT_RUN")
        self.assertEqual(summary["counts"]["total"], len(COMP_CASE_IDS))
        self.assertEqual(summary["counts"]["not_run"], len(COMP_CASE_IDS))
        self.assertEqual(summary["counts"]["passed"], 0)

        # Even if PG16 is ready, missing C1 API must block schema verification when require_c1_api=True
        cfg_pg_only = TargetConfig(
            pg_dsn="postgresql://postgres:x@127.0.0.1:5432/test_db",
            disposable_env_confirmed=True,
        )
        drv_pg_only = C1CommercialDriver(config=cfg_pg_only, pg=Postgres16Harness(cfg_pg_only))
        with patch.object(drv_pg_only.pg, "ensure_ready", return_value="16.3"):
            with self.assertRaises(BlockedExternalDependency):
                drv_pg_only.check_c05_schema_constraints(require_c1_api=True)

    def test_comp_01_through_05_positive_and_negative_controls(self) -> None:
        assert_comp_01_stock_race(300, 0, 300, 1, [200, 409])
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_01_stock_race(300, 0, 301, 1, [200, 200])

        assert_comp_02_goal_cap_race(500, 1_300_000, 500, 1_270_000)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_02_goal_cap_race(500, 1_300_000, 500, 1_300_001)

        assert_comp_03_bilateral_approvals(
            {"offer_state": "OPEN", "approval_count": 1, "agreement_count": 0, "stock_unchanged": True},
            {"offer_state": "COMMITTED", "approval_count": 2, "agreement_count": 1, "receipt_count": 1},
        )
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_03_bilateral_approvals(
                {"offer_state": "COMMITTED", "approval_count": 1, "agreement_count": 1, "stock_unchanged": False},
                {"offer_state": "COMMITTED", "approval_count": 2, "agreement_count": 1, "receipt_count": 1},
            )

        assert_comp_04_idempotency_replay(
            {"recorded_action_outcome": "PENDING_OTHER_PARTY"},
            {"recorded_action_outcome": "PENDING_OTHER_PARTY", "replayed": True},
            409,
            200,
            1,
            1,
        )
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_04_idempotency_replay(
                {"recorded_action_outcome": "PENDING_OTHER_PARTY"},
                {"recorded_action_outcome": "PENDING_OTHER_PARTY", "replayed": True},
                200,  # should have been 409 on payload conflict
                200,
                1,
                2,
            )

        assert_comp_05_close_vs_commit("CLOSED", 300, 500, close_acquired_goal_lock=False)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_05_close_vs_commit("CLOSED", 0, 500, close_acquired_goal_lock=True)

    def test_comp_06_through_13_positive_and_negative_controls(self) -> None:
        assert_comp_06_goal_revision_vs_approval(409, 409, 1, 1)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_06_goal_revision_vs_approval(200, 409, 1, 1)

        assert_comp_07_counteroffer_vs_approval(2, 1, 409, 0)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_07_counteroffer_vs_approval(2, 1, 409, 1)

        assert_comp_08_post_lock_expiry(409, "EXPIRED", 0)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_08_post_lock_expiry(200, "COMMITTED", 1)

        assert_comp_09_prepare_during_closure(201, "STALE", 409, 0)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_09_prepare_during_closure(201, "PENDING", 409, 0)

        assert_comp_10_offer_or_consent_vs_closure([409, 422], 0)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_10_offer_or_consent_vs_closure([201], 1)

        assert_comp_11_lost_response_reconciliation(
            {"recorded_action_outcome": "PENDING_OTHER_PARTY", "current_offer_state": "COMMITTED", "agreement_id": "ag1", "current_state_status": "AVAILABLE"},
            {"recorded_action_outcome": "PENDING_OTHER_PARTY", "current_offer_state": "COMMITTED", "agreement_id": "ag1", "current_state_status": "AVAILABLE"},
            {"current_state_status": "UNKNOWN", "current_offer_state": None},
            0,
        )
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_11_lost_response_reconciliation(
                {"recorded_action_outcome": "PENDING_OTHER_PARTY", "current_offer_state": "OPEN", "current_state_status": "AVAILABLE"},
                {"recorded_action_outcome": "PENDING_OTHER_PARTY", "current_offer_state": "COMMITTED", "agreement_id": "ag1", "current_state_status": "AVAILABLE"},
                {"current_state_status": "UNKNOWN", "current_offer_state": None},
                0,
            )

        assert_comp_12_partial_consent_race_and_counteroffer(1, 409)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_12_partial_consent_race_and_counteroffer(2, 200)

        assert_comp_13_invalid_decisions_and_voice_only([403, 404, 409, 422], 0)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_13_invalid_decisions_and_voice_only([200], 1)

    def test_comp_14_through_20_positive_and_negative_controls(self) -> None:
        assert_comp_14_rollback_atomicity(500, 0, 0, 0, 0, 0, True)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_14_rollback_atomicity(500, 1, 0, 0, 0, 0, True)

        assert_comp_15_restart_persistence("ag1", "ag1", 1)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_15_restart_persistence("ag1", "ag1", 2)

        assert_comp_16_wishu_generation_cancel_cas(False, "CANCELLED", 3, 3)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_16_wishu_generation_cancel_cas(True, "CANCELLED", 3, 4)

        assert_comp_17_lock_order_and_retry(
            [["idempotency", "buyer_goals", "listings", "offers", "proposals", "partial_consents", "offer_approvals"]],
            ['{"code":"CONFLICT","message_key":"stale"}'],
            private_budget_canary="13987654",
        )
        with self.assertRaises(CommercialInvariantViolation):
            # acquiring buyer_goals AFTER listings violates C07!
            assert_comp_17_lock_order_and_retry([["listings", "buyer_goals"]], [])

        assert_comp_18_expiry_renew_replace_sold_out(409, False, "L2", "L1", "SOLD_OUT")
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_18_expiry_renew_replace_sold_out(200, True, "L1", "L1", "CLOSED")

        assert_comp_19_goalless_and_no_payment_delivery(300, 100, 200, 422, {"agreement_id": "ag9", "total_paise": 500000})
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_19_goalless_and_no_payment_delivery(300, 100, 200, 422, {"agreement_id": "ag9", "payment_verified": True})

        assert_comp_20_frozen_golden_partial_agreement(300, 300, 0, "SOLD_OUT", 750_000, 1_280_000, 300, 200, 530_000)
        with self.assertRaises(CommercialInvariantViolation):
            assert_comp_20_frozen_golden_partial_agreement(300, 300, 0, "SOLD_OUT", 750_000, 1_280_000, 300, 200, 1_280_000)


if __name__ == "__main__":
    unittest.main()
