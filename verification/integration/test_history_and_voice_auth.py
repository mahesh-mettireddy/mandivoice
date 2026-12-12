"""Contract tests (positive + negative) for Final Freeze R2 Voice Authorization, Evidence & Audio (T13 / V01-V07)."""

from __future__ import annotations

import hashlib
import unittest

from verification.integration.config import TargetConfig
from verification.integration.evidence import EXIT_BLOCKED
from verification.integration.history_voice_suite import (
    HistoryVoiceContractViolation,
    assert_v01_multilingual_voice_decisions,
    assert_v02_voice_negative_phrase_and_noise_rejection,
    assert_v03_challenge_binding_and_replay_guards,
    assert_v04_evidence_bytea_and_mediarecorder_bounds,
    assert_v05_evidence_failure_and_replay_recovery,
    assert_v06_voice_concurrency_and_reconciliation,
    assert_v07_browser_audio_hardware_lifecycle,
    run_history_voice_suite,
)


class VoiceAuthorizationAndEvidenceTests(unittest.TestCase):
    def test_offline_suite_fails_closed_when_c1_absent(self) -> None:
        summary, ec = run_history_voice_suite(TargetConfig())
        self.assertEqual(ec, EXIT_BLOCKED)
        self.assertEqual(summary["overall_status"], "NOT_RUN")
        self.assertEqual(summary["counts"]["not_run"], 11)

    def test_v01_multilingual_explicit_decisions_and_negative_mixed_intent(self) -> None:
        valid_cases = [
            {"locale": "en-IN", "intended_decision": "APPROVE", "transcript": "Yes, approve", "readback_matched_canonical_terms": True, "mixed_meaning": False, "challenge_bound": True, "executed_decision": "APPROVE"},
            {"locale": "hi-IN", "intended_decision": "APPROVE", "transcript": "हाँ, मंज़ूर करो", "readback_matched_canonical_terms": True, "mixed_meaning": False, "challenge_bound": True, "executed_decision": "APPROVE"},
            {"locale": "te-IN", "intended_decision": "REJECT", "transcript": "వద్దు, తిరస్కరించు", "readback_matched_canonical_terms": True, "mixed_meaning": False, "challenge_bound": True, "executed_decision": "REJECT"},
            {"locale": "mixed", "intended_decision": "APPROVE", "transcript": "Yes approve karo", "readback_matched_canonical_terms": True, "mixed_meaning": False, "challenge_bound": True, "executed_decision": "APPROVE"},
        ]
        assert_v01_multilingual_voice_decisions(valid_cases)
        # Missing readback verification or mixed meaning must fail
        bad = [dict(valid_cases[0], readback_matched_canonical_terms=False)] + valid_cases[1:]
        with self.assertRaises(HistoryVoiceContractViolation):
            assert_v01_multilingual_voice_decisions(bad)

    def test_v02_hostile_phrases_noise_echo_and_consent_decline_controls(self) -> None:
        tags = [
            "yes_but_change_price",
            "do_not_approve",
            "approved_earlier_now_disagree",
            "unrelated_ordinary_yes",
            "silence_or_ambiguous",
            "crosstalk_noise",
            "tts_echo",
            "unsupported_language",
            "unreliable_confidence",
        ]
        base_scenarios = [
            {"scenario_tag": t, "commercial_approval_executed": False, "stock_or_agreement_delta": 0, "http_status": 422, "outcome": "REJECTED_UNSAFE_INTENT"}
            for t in tags
        ] + [
            {"scenario_tag": "recording_consent_declined", "commercial_approval_executed": False, "commercial_rejection_recorded": False, "manual_fallback_preserved": True, "stock_or_agreement_delta": 0}
        ]
        assert_v02_voice_negative_phrase_and_noise_rejection(base_scenarios)

        # Negative control 1: "Yes, but change the price" accidentally approves -> fail!
        bad_exec = [dict(base_scenarios[0], commercial_approval_executed=True)] + base_scenarios[1:]
        with self.assertRaises(HistoryVoiceContractViolation):
            assert_v02_voice_negative_phrase_and_noise_rejection(bad_exec)

        # Negative control 2: Declining recording consent wrongly rejects the offer -> fail!
        bad_consent = base_scenarios[:-1] + [dict(base_scenarios[-1], commercial_rejection_recorded=True)]
        with self.assertRaises(HistoryVoiceContractViolation):
            assert_v02_voice_negative_phrase_and_noise_rejection(bad_consent)

    def test_v03_v04_v05_v06_v07_challenge_bytea_bounds_failure_and_hardware_lifecycle(self) -> None:
        assert_v03_challenge_binding_and_replay_guards(
            challenge_ttl_s=90.0,
            proposal_remaining_ttl_s=120.0,
            reused_challenge_status=409,
            prerecorded_replay_status=409,
            changed_terms_status=409,
            revoked_session_status=401,
            simultaneous_manual_voice_winners=1,
            unknown_reconciliation_outcome="UNKNOWN",
            reconciled_with_same_action_key=True,
            speaker_identity_claimed=False,
            anti_spoof_claimed=False,
        )
        for bad_kw in (
            {"challenge_ttl_s": 91.0},
            {"reused_challenge_status": 200},
            {"prerecorded_replay_status": 200},
            {"speaker_identity_claimed": True},
            {"anti_spoof_claimed": True},
            {"unknown_reconciliation_outcome": "COMMITTED"},
        ):
            kw = {
                "challenge_ttl_s": 90.0,
                "proposal_remaining_ttl_s": 120.0,
                "reused_challenge_status": 409,
                "prerecorded_replay_status": 409,
                "changed_terms_status": 409,
                "revoked_session_status": 401,
                "simultaneous_manual_voice_winners": 1,
                "unknown_reconciliation_outcome": "UNKNOWN",
                "reconciled_with_same_action_key": True,
            }
            kw.update(bad_kw)
            with self.assertRaises(HistoryVoiceContractViolation):
                assert_v03_challenge_binding_and_replay_guards(**kw)

        raw = b"RIFF_VALID_TEST_PCM_BYTES"
        ev = {
            "recording_consent_explicit": True,
            "duration_s": 4.2,
            "mime_type": "audio/webm",
            "audio_sha256": hashlib.sha256(raw).hexdigest(),
            "original_provider_transcript": "Yes approve",
            "corrected_transcript": None,
            "original_bytes_mutated": False,
            "proposal_id": "prop_1",
            "terms_version": 2,
            "terms_hash": "h2",
            "actor_id": "u_buyer",
            "session_ref": "sess_ref_1",
            "challenge_id": "ch_1",
            "prompt_snapshot": "Approve 300kg at Rs 25/kg?",
            "outcome": "COMMITTED",
            "terminal_metadata_immutable": True,
        }
        assert_v04_evidence_bytea_and_mediarecorder_bounds(
            ev,
            original_audio_bytes=raw,
            cross_account_get_status=404,
            recorder_negotiated_mime="audio/webm",
            supported_recorder_mimes=["audio/webm", "audio/ogg"],
            over_limit_confirmation_status=413,
            truncated_or_bad_mime_status=422,
            temporary_transcode_used=True,
            original_bytes_preserved_after_transcode=True,
        )
        with self.assertRaises(HistoryVoiceContractViolation):
            # Hash mismatch rejected
            assert_v04_evidence_bytea_and_mediarecorder_bounds(
                dict(ev, audio_sha256="0" * 64),
                original_audio_bytes=raw,
                cross_account_get_status=404,
                recorder_negotiated_mime="audio/webm",
                supported_recorder_mimes=["audio/webm"],
                over_limit_confirmation_status=413,
                truncated_or_bad_mime_status=422,
            )
        with self.assertRaises(HistoryVoiceContractViolation):
            # > 1 MiB confirmation bytes rejected
            big = b"x" * (1_048_576 + 1)
            assert_v04_evidence_bytea_and_mediarecorder_bounds(
                dict(ev, audio_sha256=hashlib.sha256(big).hexdigest()),
                original_audio_bytes=big,
                cross_account_get_status=404,
                recorder_negotiated_mime="audio/webm",
                supported_recorder_mimes=["audio/webm"],
                over_limit_confirmation_status=413,
                truncated_or_bad_mime_status=422,
            )

        assert_v05_evidence_failure_and_replay_recovery(
            evidence_store_failure_status=503,
            commercial_mutations_on_evidence_failure=0,
            manual_fallback_status=200,
            stt_reinvoked_on_idempotent_replay=False,
            failed_guard_recorded_outcome="STALE",
            failed_guard_stock_delta=0,
            unknown_outcome_after_db_error="UNKNOWN",
            reconciled_by_stable_action_key=True,
        )
        with self.assertRaises(HistoryVoiceContractViolation):
            assert_v05_evidence_failure_and_replay_recovery(
                evidence_store_failure_status=503,
                commercial_mutations_on_evidence_failure=0,
                manual_fallback_status=200,
                stt_reinvoked_on_idempotent_replay=True,
                failed_guard_recorded_outcome="STALE",
                failed_guard_stock_delta=0,
                unknown_outcome_after_db_error="UNKNOWN",
                reconciled_by_stable_action_key=True,
            )

        assert_v06_voice_concurrency_and_reconciliation(
            simultaneous_agreements_committed=1,
            stock_before_kg=300,
            stock_after_kg=0,
            agreed_qty_kg=300,
            changed_terms_voice_status=409,
            historical_action_outcome="PENDING_OTHER_PARTY",
            live_current_offer_state="COMMITTED",
        )
        assert_v07_browser_audio_hardware_lifecycle(
            mic_denied_manual_usable=True,
            tts_stopped_before_capture=True,
            overlapping_tts_and_mic=False,
            background_mic_active=False,
            tracks_stopped_on_account_switch=True,
            tts_failure_canonical_text_visible=True,
            simulated_waveform_used=False,
        )
        with self.assertRaises(HistoryVoiceContractViolation):
            assert_v07_browser_audio_hardware_lifecycle(
                mic_denied_manual_usable=True,
                tts_stopped_before_capture=False,
                overlapping_tts_and_mic=True,
                background_mic_active=False,
                tracks_stopped_on_account_switch=True,
                tts_failure_canonical_text_visible=True,
                simulated_waveform_used=False,
            )


if __name__ == "__main__":
    unittest.main()
