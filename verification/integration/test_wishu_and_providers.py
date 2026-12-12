"""Positive & negative contract tests for Wishu TurnRequest/Interpretation & Provider Fault Policy (B5)."""

from __future__ import annotations

import unittest

from verification.integration.config import TargetConfig
from verification.integration.evidence import EXIT_BLOCKED
from verification.integration.wishu_provider_suite import (
    WishuProviderContractViolation,
    assert_clarification_defaults_and_turn_lifecycle,
    assert_p02_google_provider_capability,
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
        # Empty / whitespace-only text and exact 4000 vs 4001 char boundaries
        with self.assertRaises(WishuProviderContractViolation):
            validate_turn_request_contract({"modality": "TEXT", "text": "   \t\n "})
        validate_turn_request_contract({"modality": "TEXT", "text": "a" * 4000})
        with self.assertRaises(WishuProviderContractViolation):
            validate_turn_request_contract({"modality": "TEXT", "text": "x" * 4001})

        # Exact audio duration (30.0s), size (5 MiB), non-finite/bool/over-limit checks
        validate_turn_request_contract(
            {
                "modality": "AUDIO",
                "upload_id": "up_boundary",
                "mime_type": "audio/wav",
                "audio_duration_s": 30.0,
                "audio_size_bytes": 5 * 1024 * 1024,
            }
        )
        for bad_audio in (
            {"modality": "AUDIO", "upload_id": "u", "mime_type": "audio/webm", "audio_duration_s": 30.01, "audio_size_bytes": 100},
            {"modality": "AUDIO", "upload_id": "u", "mime_type": "audio/webm", "audio_duration_s": float("nan"), "audio_size_bytes": 100},
            {"modality": "AUDIO", "upload_id": "u", "mime_type": "audio/webm", "audio_duration_s": 0.0, "audio_size_bytes": 100},
            {"modality": "AUDIO", "upload_id": "u", "mime_type": "audio/webm", "audio_duration_s": 5.0, "audio_size_bytes": (5 * 1024 * 1024) + 1},
            {"modality": "AUDIO", "upload_id": "u", "mime_type": "audio/flac", "audio_duration_s": 5.0, "audio_size_bytes": 100},
            {"modality": "AUDIO", "upload_id": "u", "mime_type": "audio/webm", "audio_duration_s": True, "audio_size_bytes": 100},
        ):
            with self.assertRaises(WishuProviderContractViolation):
                validate_turn_request_contract(bad_audio)

        # Valid ModelInterpretation variants
        validate_model_interpretation_contract(
            {
                "intent": "CREATE_DRAFT",
                "target": {"kind": "SELLER_DRAFT"},
                "patches": [{"field": "quantity_kg", "op": "SET", "proposed_value": 300, "source_quote": "300 kg"}],
            },
            tools_called_this_turn=["market_reference", "seller_draft_patch"],
            source_transcript="300 kg tomato",
        )
        validate_model_interpretation_contract({"intent": "INFORMATION", "requested_tool": "market_reference"})
        validate_model_interpretation_contract(
            {"intent": "CLARIFY", "ambiguity": {"field": "quantity_kg", "reason": "Multiple weights mentioned"}},
        )

        # T05 negative controls for empty, incomplete, ungrounded, duplicate, contradictory & forbidden interpretations
        for bad_interp in (
            {},
            {"intent": "UNKNOWN_INTENT"},
            {"intent": "CREATE_DRAFT", "target": {"kind": "SELLER_DRAFT"}, "patches": []},
            {"intent": "CREATE_DRAFT", "patches": [{"field": "quantity_kg", "op": "SET", "proposed_value": 300, "source_quote": "300 kg"}]},
            {"intent": "INFORMATION", "patches": [{"field": "quantity_kg", "op": "SET", "proposed_value": 300, "source_quote": "300 kg"}]},
            {"intent": "CLARIFY", "ambiguity": {"field": "quantity_kg", "reason": ""}},
            {
                "intent": "CREATE_DRAFT",
                "target": {"kind": "SELLER_DRAFT"},
                "patches": [{"field": "quantity_kg", "op": "SET", "proposed_value": 300, "source_quote": "300 kg"}],
                "ambiguity": {"field": "price", "reason": "ambiguous price"},
            },
            {
                "intent": "PATCH_DRAFT",
                "target": {"kind": "SELLER_DRAFT", "id": "d1"},
                "patches": [
                    {"field": "quantity_kg", "op": "SET", "proposed_value": 300, "source_quote": "300 kg"},
                    {"field": "quantity_kg", "op": "SET", "proposed_value": 400, "source_quote": "400 kg"},
                ],
            },
            {"intent": "CREATE_DRAFT", "approved": True},
            {"intent": "CREATE_DRAFT", "unexpected_key": 1},
            {"intent": "INFORMATION", "requested_tool": "commit_agreement"},
            {"intent": "INFORMATION", "requested_tool": "nonexistent_tool"},
        ):
            with self.assertRaises(WishuProviderContractViolation):
                validate_model_interpretation_contract(bad_interp)

        with self.assertRaises(WishuProviderContractViolation):
            validate_model_interpretation_contract(
                {
                    "intent": "CREATE_DRAFT",
                    "target": {"kind": "SELLER_DRAFT"},
                    "patches": [{"field": "quantity_kg", "op": "SET", "proposed_value": 300, "source_quote": "999 kg"}],
                },
                source_transcript="300 kg tomato",
            )
        with self.assertRaises(WishuProviderContractViolation):
            validate_model_interpretation_contract(
                {"intent": "INFORMATION"},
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
            provider_config={
                "llm_provider": "google_genai",
                "stt_provider": "google",
                "tts_provider": "google",
                "thinking_level": "LOW",
                "max_attempts": 2,
                "turn_deadline_s": 20,
                "llm_deadline_s": 12,
            },
            error_category="TIMEOUT",
            attempts_made=2,
            fallback_invoked_on_refusal_or_ambiguity=False,
            tts_failure_turn_result={"speech_status": "FAILED", "canonical_text": "Agreement committed."},
            health_ready_status_when_ai_disabled=200,
        )
        # Thinking omitted cleanly when thinking_supported=False
        assert_provider_resilience_contract(
            provider_config={
                "llm_provider": "google",
                "stt_provider": "google",
                "tts_provider": "google",
                "thinking_supported": False,
                "max_attempts": 2,
                "turn_deadline_s": 20,
                "llm_deadline_s": 12,
            },
            error_category="TIMEOUT",
            attempts_made=1,
            fallback_invoked_on_refusal_or_ambiguity=False,
        )
        # T15 negative controls: Wispr/Bedrock/unsupported thinking/fabricated P02 capability must fail
        for bad_cfg in (
            {"stt_provider": "wispr", "thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
            {"llm_provider": "bedrock", "thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
            {"aws_adapter_enabled": True, "thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
            {"wispr_enabled": True, "thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
            {"external_tracing_enabled": True, "thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
            {"thinking_supported": False, "thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
        ):
            with self.assertRaises(WishuProviderContractViolation):
                assert_provider_resilience_contract(
                    provider_config=bad_cfg,
                    error_category="TIMEOUT",
                    attempts_made=1,
                    fallback_invoked_on_refusal_or_ambiguity=False,
                )

        assert_p02_google_provider_capability(
            {
                "model_id": "gemini-3.5-flash-lite",
                "api_name": "google_genai",
                "sdk_name": "google-genai",
                "region": "asia-south1",
                "entitlement_verified": True,
                "structured_output_verified": True,
                "sample_count": 5,
                "latency_p50_ms": 640.0,
                "latency_p95_ms": 1120.0,
            }
        )
        with self.assertRaises(WishuProviderContractViolation):
            assert_p02_google_provider_capability(
                {
                    "model_id": "gemini-3.5-flash-lite",
                    "api_name": "google_genai",
                    "sdk_name": "google-genai",
                    "region": "asia-south1",
                    "entitlement_verified": False,
                    "structured_output_verified": True,
                    "sample_count": 5,
                    "latency_p50_ms": 640.0,
                    "latency_p95_ms": 1120.0,
                }
            )
        with self.assertRaises(WishuProviderContractViolation):
            # REFUSAL must never retry or invoke fallback
            assert_provider_resilience_contract(
                provider_config={"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
                error_category="REFUSAL",
                attempts_made=2,
                fallback_invoked_on_refusal_or_ambiguity=True,
            )

        # Negative controls for negative/bool attempts, NaN latency, local inference & fabricated speech AVAILABLE
        for kwargs in (
            {
                "provider_config": {"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
                "error_category": "TIMEOUT",
                "attempts_made": True,
                "fallback_invoked_on_refusal_or_ambiguity": False,
            },
            {
                "provider_config": {"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
                "error_category": "TIMEOUT",
                "attempts_made": -1,
                "fallback_invoked_on_refusal_or_ambiguity": False,
            },
            {
                "provider_config": {"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
                "error_category": "TIMEOUT",
                "attempts_made": 1,
                "fallback_invoked_on_refusal_or_ambiguity": False,
                "latency_ms": float("nan"),
            },
            {
                "provider_config": {"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12, "local_inference_enabled": True},
                "error_category": "TIMEOUT",
                "attempts_made": 1,
                "fallback_invoked_on_refusal_or_ambiguity": False,
            },
            {
                "provider_config": {"thinking_level": "LOW", "max_attempts": 2, "turn_deadline_s": 20, "llm_deadline_s": 12},
                "error_category": "TIMEOUT",
                "attempts_made": 1,
                "fallback_invoked_on_refusal_or_ambiguity": False,
                "tts_success_turn_result": {"speech_status": "AVAILABLE", "canonical_text": "Done."},  # missing audio_ref/audio_bytes
            },
        ):
            with self.assertRaises(WishuProviderContractViolation):
                assert_provider_resilience_contract(**kwargs)


if __name__ == "__main__":
    unittest.main()
