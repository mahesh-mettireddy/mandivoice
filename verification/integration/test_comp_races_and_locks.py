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
    assert_comp_13_r2_human_and_voice_authorization,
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
    def test_all_cases_bound_and_missing_observations_fail(self) -> None:
        from unittest.mock import patch
        from verification.integration.live_commerce import COMMERCIAL_CASES
        from verification.integration.evidence import EXIT_FAIL

        self.assertEqual(set(COMMERCIAL_CASES), set(COMP_CASE_IDS) - {"DB-SCHEMA"})
        cfg = TargetConfig()
        driver = C1CommercialDriver(config=cfg, pg=Postgres16Harness(cfg))
        with patch.object(C1CommercialDriver, "verify_prerequisites", return_value={"c1_identity": {"service":"mandivoice"}}), patch.object(
            C1CommercialDriver, "check_c05_schema_constraints", return_value={"valid":False}
        ):
            summary, code = driver.run_live_suite({"COMP-01": lambda _: {}})
        self.assertEqual(code, EXIT_FAIL)
        case = next(c for c in summary["cases"] if c["case_id"]=="COMP-01")
        self.assertEqual(case["status"],"FAIL")
        self.assertEqual(case["error"],"ValueError")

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

        # T12 (R2 D04/D07/COMP-13): valid manual + evidence-backed voice permitted; model/unchallenged/combined shortcuts rejected
        valid_manual = {
            "authenticated": True,
            "csrf_valid": True,
            "session_valid": True,
            "terms_version_matched": True,
            "expected_hash_matched": True,
            "not_expired": True,
            "consent_satisfied": True,
            "status": 200,
        }
        valid_voice = {
            **valid_manual,
            "recording_consent_explicit": True,
            "active_challenge_valid": True,
            "evidence_persisted": True,
            "explicit_unambiguous_intent": True,
            "status": 200,
        }
        assert_comp_13_r2_human_and_voice_authorization(
            manual_human_decision=valid_manual,
            voice_human_decision=valid_voice,
            model_decision_statuses=[403, 422],
            ordinary_chat_assent_statuses=[409, 422],
            combined_submit_and_approve_status=422,
            combined_consent_and_agreement_status=422,
            offer_submit_created_approval=False,
            counteroffer_submit_created_approval=False,
            counteroffer_invalidated_prior_approvals=True,
            counteroffer_invalidated_prior_consent=True,
            shared_dialog_combined_backend_decisions=False,
            unauthorized_consequential_deltas=0,
        )
        # Negative controls: voice without persisted evidence / consent / challenge, model approval=200, combined submit+approve=200
        for bad_kwargs in (
            {"voice_human_decision": {**valid_voice, "evidence_persisted": False, "status": 200}},
            {"voice_human_decision": {**valid_voice, "active_challenge_valid": False, "status": 200}},
            {"voice_human_decision": {**valid_voice, "recording_consent_explicit": False, "status": 200}},
            {"model_decision_statuses": [200]},
            {"ordinary_chat_assent_statuses": [200]},
            {"combined_submit_and_approve_status": 200},
            {"combined_consent_and_agreement_status": 200},
            {"offer_submit_created_approval": True},
            {"counteroffer_invalidated_prior_approvals": False},
            {"shared_dialog_combined_backend_decisions": True},
        ):
            base = {
                "manual_human_decision": valid_manual,
                "voice_human_decision": valid_voice,
                "model_decision_statuses": [403],
                "ordinary_chat_assent_statuses": [409],
                "combined_submit_and_approve_status": 422,
                "combined_consent_and_agreement_status": 422,
                "offer_submit_created_approval": False,
                "counteroffer_submit_created_approval": False,
                "counteroffer_invalidated_prior_approvals": True,
                "counteroffer_invalidated_prior_consent": True,
                "shared_dialog_combined_backend_decisions": False,
                "unauthorized_consequential_deltas": 0,
            }
            base.update(bad_kwargs)
            with self.assertRaises(CommercialInvariantViolation):
                assert_comp_13_r2_human_and_voice_authorization(**base)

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

    def test_t08_semantic_pg16_catalog_validation_positive_and_negative(self) -> None:
        import copy
        from verification.integration.c1_commercial_driver import (
            REQUIRED_C05_TABLES,
            REQUIRED_C05_INDEX_TABLES,
            REQUIRED_COLUMN_TYPES,
            REQUIRED_FOREIGN_KEYS,
            REQUIRED_UNIQUE_SCOPES,
            validate_c05_pg_catalog,
        )

        # Build a realistic compliant synthetic PG16 catalog fixture (without live PG16)
        cols: dict[str, dict[str, dict[str, object]]] = {}
        for tbl, cmap in REQUIRED_COLUMN_TYPES.items():
            cols[tbl] = {col: {"data_type": types[0], "udt_name": types[0], "nullable": False} for col, types in cmap.items()}

        indexes: dict[str, list[dict[str, object]]] = {}
        for tbl, ucols in REQUIRED_UNIQUE_SCOPES:
            indexes.setdefault(tbl, []).append({"unique": True, "primary": False, "columns": list(ucols), "predicate": None})
        indexes.setdefault("partial_consents", []).append(
            {
                "unique": True,
                "primary": False,
                "columns": ["bound_offer_id", "bound_terms_version"],
                "predicate": "(((state)::text = 'VALID'::text) AND (bound_offer_id IS NOT NULL))",
            }
        )
        for tbl in REQUIRED_C05_INDEX_TABLES:
            indexes.setdefault(tbl, []).append({"unique": False, "primary": False, "columns": ["id"], "predicate": None})

        valid_catalog = {
            "tables": list(REQUIRED_C05_TABLES) + ["alembic_version"],
            "columns": cols,
            "checks": {
                "listings": [
                    "CHECK ((remaining_qty_kg >= 0) AND (remaining_qty_kg <= initial_qty_kg))",
                    "CHECK ((ask_rate_paise_per_kg > 0))",
                ],
                "buyer_goals": [
                    "CHECK (((budget_mode = 'CAPPED') AND (budget_paise >= 0)) OR (budget_mode IN ('UNKNOWN','UNLIMITED')))",
                ],
                "offer_terms": [
                    "CHECK ((qty_kg > 0) AND (rate_paise_per_kg > 0) AND (total_paise = qty_kg * rate_paise_per_kg))",
                ],
                "agreements": [
                    "CHECK ((qty_kg > 0) AND (rate_paise_per_kg > 0) AND (total_paise = qty_kg * rate_paise_per_kg))",
                ],
                "partial_consents": [
                    "CHECK (state IN ('VALID', 'INVALIDATED'))",
                ],
            },
            "indexes": indexes,
            "foreign_keys": [{"table": t, "ref_table": r, "delete_rule": "RESTRICT"} for t, r in REQUIRED_FOREIGN_KEYS],
            "cascade_fks": [],
            "alembic_revisions": ["0001_c05_initial"],
        }

        res_ok = validate_c05_pg_catalog(valid_catalog, expected_alembic_revision="0001_c05_initial")
        self.assertTrue(res_ok["valid"], msg=f"Unexpected errors: {res_ok['errors']}")

        # 1. Bogus/unrelated CHECK constraint on listings fails semantic check even though count >= 1
        cat_bad_chk = copy.deepcopy(valid_catalog)
        cat_bad_chk["checks"]["listings"] = ["CHECK ((1 = 1))"]
        self.assertFalse(validate_c05_pg_catalog(cat_bad_chk)["valid"])

        domain = copy.deepcopy(valid_catalog)
        domain["checks"]["listings"] = [check for check in domain["checks"]["listings"] if "ask_rate" not in check]
        self.assertFalse(validate_c05_pg_catalog(domain)["valid"])
        rate = {"table":"listings","column":"ask_rate_paise_per_kg",
                "definition":"CHECK (VALUE >= 1 AND VALUE <= 1000000)"}
        domain["domain_checks"] = [rate]
        self.assertTrue(validate_c05_pg_catalog(domain)["valid"])
        for change in ({"column":"qty_kg"},{"table":"quote_rows"},{"definition":"CHECK (VALUE >= 0 AND VALUE <= 1000000)"}):
            domain["domain_checks"] = [{**rate, **change}]
            self.assertFalse(validate_c05_pg_catalog(domain)["valid"])

        # 2. Incorrect money column type (double precision instead of bigint) fails
        cat_float_col = copy.deepcopy(valid_catalog)
        cat_float_col["columns"]["listings"]["ask_rate_paise_per_kg"] = {"data_type": "double precision", "udt_name": "float8"}
        self.assertFalse(validate_c05_pg_catalog(cat_float_col)["valid"])

        # 3. partial_consents unique index missing WHERE predicate fails
        cat_no_pred = copy.deepcopy(valid_catalog)
        for idx in cat_no_pred["indexes"]["partial_consents"]:
            if idx["columns"] == ["bound_offer_id", "bound_terms_version"]:
                idx["predicate"] = None
        self.assertFalse(validate_c05_pg_catalog(cat_no_pred)["valid"])

        # 4. Missing unique scope on agreements(offer_id) fails
        cat_no_uniq_ag = copy.deepcopy(valid_catalog)
        cat_no_uniq_ag["indexes"]["agreements"] = [i for i in cat_no_uniq_ag["indexes"]["agreements"] if not i.get("unique")]
        self.assertFalse(validate_c05_pg_catalog(cat_no_uniq_ag)["valid"])

        # 5. Multiple alembic heads or wrong expected revision fails
        cat_multi_head = copy.deepcopy(valid_catalog)
        cat_multi_head["alembic_revisions"] = ["0001_a", "0002_b"]
        self.assertFalse(validate_c05_pg_catalog(cat_multi_head)["valid"])
        self.assertFalse(validate_c05_pg_catalog(valid_catalog, expected_alembic_revision="0002_other")["valid"])

        # 6. CASCADE FK fails
        cat_casc = copy.deepcopy(valid_catalog)
        cat_casc["cascade_fks"] = [{"table": "offers", "ref_table": "listings", "delete_rule": "CASCADE"}]
        self.assertFalse(validate_c05_pg_catalog(cat_casc)["valid"])


if __name__ == "__main__":
    unittest.main()
