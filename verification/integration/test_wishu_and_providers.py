"""Positive & negative contract tests for Wishu TurnRequest/Interpretation & Provider Fault Policy (B5)."""

from __future__ import annotations

import unittest

from verification.integration.config import TargetConfig
from verification.integration.evidence import EXIT_BLOCKED
from verification.integration.wishu_provider_suite import (
    WishuProviderContractViolation,
    assert_clarification_defaults_and_turn_lifecycle,
    assert_provider_resilience_contract,
    run_wishu_provider_suite,
    validate_model_interpretation_contract,
    validate_turn_request_contract,
)


class WishuAndProviderContractTests(unittest.TestCase):
    def test_offline_suite_fails_closed_without_paid_provider_calls(self) -> None:
        summary, ec = run_wishu_provider_suite(TargetConfig())
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["overall_status"], "NOT_RUN")
        self.assertEqual(summary["counts"]["not_run"], 3)

    def test_wishu01_turn_request_xor_size_and_interpretation_union(self) -> None:
        validate_turn_request_contract({"modality": "TEXT", "text": "300 kg tomato"})
        validate_turn_request_contract(
            {"modality": "AUDIO", "upload_id": "up1", "mime_type": "audio/webm", "audio_duration_s": 5.0, "audio_size_bytes": 4096}
        )
        # Simultaneous text + audio violates XOR
        with self.assertRaises(WishuProviderContractViolation):
            validate_turn_request_contract({"modality": "TEXT", "text": "hi", "upload_id": "up1"})
        # Arbitrary URL forbidden
        with self.assertRaises(WishuProviderContractViolation):
            validate_turn_request_contract({"modality": "TEXT", "text": "hi", "audio_url": "https://evil.invalid/a.wav"})
        # > 4000 chars rejected
        with self.assertRaises(WishuProviderContractViolation):
            validate_turn_request_contract({"modality": "TEXT", "text": "x" * 4001})

        validate_model_interpretation_contract(
            {"intent": "CREATE_DRAFT", "target": {"kind": "SELLER_DRAFT"}, "patches": []},
            tools_called_this_turn=["market_reference", "seller_draft_patch"],
        )
        with self.assertRaises(WishuProviderContractViolation):
            validate_model_interpretation_contract({"intent": "CREATE_DRAFT", "approved": True})
        with self.assertRaises(WishuProviderContractViolation):
            validate_model_interpretation_contract({"intent": "CREATE_DRAFT", "unexpected_key": 1})
        with self.assertRaises(WishuProviderContractViolation):
            validate_model_interpretation_contract(
                {"intent": "CREATE_DRAFT"},
                tools_called_this_turn=["t1", "t2", "t3", "t4"],  # >3 tools forbidden
            )

    def test_wishu02_03_defaults_multi_commodity_and_provider_resilience(self) -> None:
        assert_clarification_defaults_and_turn_lifecycle(
            turn_result={"turn_count": 1, "elapsed_ms": 420.5},
            profile_defaults_applied=[{"field": "language", "origin": "CONFIRMED_PROFILE", "visible_in_review": True}],
            multi_commodity_inserted_count=2,
            multi_commodity_expected_count=2,
        )
        with self.assertRaises(WishuProviderContractViolation):
            assert_clarification_defaults_and_turn_lifecycle(
                turn_result={"turn_count": 1, "elapsed_ms": 420.5},
                profile_defaults_applied=[],
                multi_commodity_inserted_count=1,
                multi_commodity_expected_count=2,
            )

        assert_provider_resilience_contract(
            provider_config={"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
            error_category="TIMEOUT",
            attempts_made=2,
            fallback_invoked_on_refusal_or_ambiguity=False,
            tts_failure_turn_result={"speech_status": "FAILED", "canonical_text": "Agreement committed."},
            health_ready_status_when_ai_disabled=200,
        )
        with self.assertRaises(WishuProviderContractViolation):
            # REFUSAL must never retry or invoke fallback
            assert_provider_resilience_contract(
                provider_config={"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
                error_category="REFUSAL",
                attempts_made=2,
                fallback_invoked_on_refusal_or_ambiguity=True,
            )


if __name__ == "__main__":
    unittest.main()
