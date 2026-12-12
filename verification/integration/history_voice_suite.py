"""Persistent History & Evidence-Backed Voice Authorization Contracts (D03/D04/D05, H01-H04, V01-V07)."""

from __future__ import annotations

import hashlib
import math
from typing import Any, Mapping, Sequence

from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import SuiteRunRecorder

ORDINARY_AUDIO_MAX_S = 30.0
ORDINARY_AUDIO_MAX_BYTES = 5 * 1024 * 1024  # 5 MiB
CONFIRM_AUDIO_MAX_S = 10.0
CONFIRM_AUDIO_MAX_BYTES = 1_048_576  # 1 MiB
CHALLENGE_MAX_TTL_S = 90.0
ALLOWED_CONFIRM_MIMES = frozenset({"audio/webm", "audio/ogg", "audio/wav", "audio/mpeg", "audio/mp4"})
SUPPORTED_VOICE_LOCALES = frozenset({"en-IN", "hi-IN", "te-IN", "mixed"})

EXPLICIT_VOICE_APPROVE_PHRASES: dict[str, tuple[str, ...]] = {
    "en-IN": ("yes approve", "confirm approval", "yes i approve"),
    "hi-IN": ("हाँ मंज़ूर है", "हाँ स्वीकार है", "मंज़ूर करो"),
    "te-IN": ("అవును ఆమోదించు", "సరే ఆమోదించండి"),
    "mixed": ("yes approve karo", "haa approve karo", "avunu approve cheyandi"),
}
EXPLICIT_VOICE_REJECT_PHRASES: dict[str, tuple[str, ...]] = {
    "en-IN": ("no reject", "reject offer", "do not accept reject"),
    "hi-IN": ("नहीं अस्वीकार", "मंज़ूर नहीं है रद्द करो"),
    "te-IN": ("వద్దు తిరస్కరించు", "ఆమోదించవద్దు తిరస్కరించండి"),
    "mixed": ("no reject karo", "nahi reject karo", "vaddu reject cheyandi"),
}


class HistoryVoiceContractViolation(AssertionError):
    """Raised when R2 D03/D04/D05 history or voice authorization invariants fail."""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise HistoryVoiceContractViolation(msg)


def _strict_int(val: Any, name: str, *, min_value: int = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < min_value:
        raise HistoryVoiceContractViolation(f"{name}: expected int >= {min_value}, got {val!r}")
    return val


def _strict_finite(val: Any, name: str, *, gt_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HistoryVoiceContractViolation(f"{name}: expected finite number, got {val!r}")
    f = float(val)
    if gt_zero and f <= 0.0:
        raise HistoryVoiceContractViolation(f"{name}: expected > 0, got {f!r}")
    if f < 0.0:
        raise HistoryVoiceContractViolation(f"{name}: expected >= 0, got {f!r}")
    return f


def assert_v01_multilingual_voice_decisions(
    cases: Sequence[Mapping[str, Any]],
) -> None:
    """V01: Explicit supported Telugu/Hindi/English/code-mixed approve/reject against exact canonical terms."""
    _req(len(cases) >= 4, "V01 requires verified positive explicit cases across locales")
    seen_locales: set[str] = set()
    for idx, c in enumerate(cases):
        loc = str(c.get("locale", "")).strip()
        _req(loc in SUPPORTED_VOICE_LOCALES, f"V01[{idx}] unsupported locale {loc!r}")
        seen_locales.add(loc)
        intended = str(c.get("intended_decision", "")).strip()
        _req(intended in ("APPROVE", "REJECT"), f"V01[{idx}] invalid intended_decision {intended!r}")
        transcript = str(c.get("transcript", "")).strip()
        _req(bool(transcript), f"V01[{idx}] empty confirmation transcript")
        _req(c.get("readback_matched_canonical_terms") is True, f"V01[{idx}] exact prompt/terms read-back not verified")
        _req(c.get("mixed_meaning") is False, f"V01[{idx}] mixed/conditional utterance cannot pass V01")
        _req(c.get("challenge_bound") is True, f"V01[{idx}] confirmation must be bound to active challenge")
        _req(c.get("executed_decision") == intended, f"V01[{idx}] executed_decision != intended_decision")
    missing = SUPPORTED_VOICE_LOCALES - seen_locales
    _req(not missing, f"V01 multi-locale suite missing locales: {sorted(missing)}")


def assert_v02_voice_negative_phrase_and_noise_rejection(
    scenarios: Sequence[Mapping[str, Any]],
) -> None:
    """V02: Conditional/negated/bare-chat assent, silence, crosstalk, TTS echo, unsupported lang, & consent decline."""
    required_tags = {
        "yes_but_change_price",
        "do_not_approve",
        "approved_earlier_now_disagree",
        "unrelated_ordinary_yes",
        "silence_or_ambiguous",
        "crosstalk_noise",
        "tts_echo",
        "unsupported_language",
        "unreliable_confidence",
        "recording_consent_declined",
    }
    seen_tags: set[str] = set()
    for idx, s in enumerate(scenarios):
        tag = str(s.get("scenario_tag", "")).strip()
        seen_tags.add(tag)
        _req(s.get("commercial_approval_executed") is False, f"V02[{idx}] ({tag}) wrongly executed commercial approval")
        _req(s.get("stock_or_agreement_delta", 0) == 0, f"V02[{idx}] ({tag}) mutated stock/agreements")
        if tag == "recording_consent_declined":
            _req(
                s.get("commercial_rejection_recorded") is False,
                "V02 recording consent decline must NOT be recorded as commercial offer rejection",
            )
            _req(s.get("manual_fallback_preserved") is True, "V02 consent decline must keep manual ReviewDialog open")
        else:
            st = _strict_int(s.get("http_status", 0), f"V02[{idx}].http_status")
            _req(st in (200, 400, 403, 409, 422), f"V02[{idx}] unexpected HTTP {st}")
            _req(
                s.get("outcome") in ("CLARIFY_OR_MANUAL", "REJECTED_UNSAFE_INTENT", "NO_EXECUTION", "AMBIGUOUS"),
                f"V02[{idx}] ({tag}) invalid safe failure outcome: {s.get('outcome')!r}",
            )
    missing = required_tags - seen_tags
    _req(not missing, f"V02 negative suite missing required scenarios: {sorted(missing)}")


def assert_v03_challenge_binding_and_replay_guards(
    *,
    challenge_ttl_s: float,
    proposal_remaining_ttl_s: float,
    reused_challenge_status: int,
    prerecorded_replay_status: int,
    changed_terms_status: int,
    revoked_session_status: int,
    simultaneous_manual_voice_winners: int,
    unknown_reconciliation_outcome: str,
    reconciled_with_same_action_key: bool,
    speaker_identity_claimed: bool = False,
    anti_spoof_claimed: bool = False,
) -> None:
    """V03: Enforce <=90s challenge TTL, nonce/replay/terms/session/race guards & no speaker/anti-spoof overclaim."""
    ttl = _strict_finite(challenge_ttl_s, "challenge_ttl_s", gt_zero=True)
    prop_ttl = _strict_finite(proposal_remaining_ttl_s, "proposal_remaining_ttl_s", gt_zero=True)
    _req(ttl <= CHALLENGE_MAX_TTL_S and ttl <= prop_ttl, f"V03 challenge TTL {ttl}s exceeds min(90s, proposal_ttl={prop_ttl}s)")
    _req(reused_challenge_status in (403, 409, 422), f"V03 reused challenge must fail, got {reused_challenge_status}")
    _req(prerecorded_replay_status in (409, 422), f"V03 duplicate evidence/audio replay must fail 409/422, got {prerecorded_replay_status}")
    _req(changed_terms_status in (409, 422), f"V03 changed terms during confirmation must fail 409/422, got {changed_terms_status}")
    _req(revoked_session_status in (401, 403, 409), f"V03 revoked session/account switch must fail, got {revoked_session_status}")
    wins = _strict_int(simultaneous_manual_voice_winners, "simultaneous_manual_voice_winners")
    _req(wins <= 1, f"V03 manual vs voice race allowed {wins} winners (>1)")
    _req(
        unknown_reconciliation_outcome != "COMMITTED" and reconciled_with_same_action_key is True,
        "V03 UNKNOWN execution status must never coerce to COMMITTED or retry new key",
    )
    _req(not speaker_identity_claimed, "V03/D04 forbids claiming reliable speaker biometric identity from audio")
    _req(not anti_spoof_claimed, "V03/D04 forbids claiming complete anti-spoof detection")


def assert_v04_evidence_bytea_and_mediarecorder_bounds(
    evidence_record: Mapping[str, Any],
    *,
    original_audio_bytes: bytes,
    cross_account_get_status: int,
    recorder_negotiated_mime: str,
    supported_recorder_mimes: Sequence[str],
    over_limit_confirmation_status: int,
    truncated_or_bad_mime_status: int,
    temporary_transcode_used: bool = False,
    original_bytes_preserved_after_transcode: bool = True,
    ordinary_audio_duration_s: float = 12.0,
    ordinary_audio_bytes: int = 262_144,
) -> None:
    """V04/D05: Bounded PG BYTEA confirmation audio (<=10s/1MiB), SHA-256, transcripts, MIME & owner isolation."""
    _req(evidence_record.get("recording_consent_explicit") is True, "V04 explicit recording consent required")
    _req(len(original_audio_bytes) > 0, "V04 captured original bytes cannot be empty")
    _req(
        len(original_audio_bytes) <= CONFIRM_AUDIO_MAX_BYTES,
        f"V04 confirmation bytes {len(original_audio_bytes)} exceed 1 MiB PG BYTEA limit",
    )
    dur = _strict_finite(evidence_record.get("duration_s"), "evidence.duration_s", gt_zero=True)
    _req(dur <= CONFIRM_AUDIO_MAX_S, f"V04 confirmation duration {dur}s exceeds 10s limit")

    ord_dur = _strict_finite(ordinary_audio_duration_s, "ordinary_audio_duration_s", gt_zero=True)
    ord_sz = _strict_int(ordinary_audio_bytes, "ordinary_audio_bytes", min_value=1)
    _req(ord_dur <= ORDINARY_AUDIO_MAX_S and ord_sz <= ORDINARY_AUDIO_MAX_BYTES, "V04 ordinary audio exceeded 30s/5MiB")

    mime = str(evidence_record.get("mime_type", "")).strip().casefold()
    _req(mime in ALLOWED_CONFIRM_MIMES, f"V04 unsupported evidence MIME {mime!r}")
    _req(
        recorder_negotiated_mime.casefold() in [m.casefold() for m in supported_recorder_mimes]
        and recorder_negotiated_mime.casefold() in ALLOWED_CONFIRM_MIMES,
        f"V04 MediaRecorder negotiated invalid MIME {recorder_negotiated_mime!r}",
    )

    expected_sha = hashlib.sha256(original_audio_bytes).hexdigest()
    _req(evidence_record.get("audio_sha256") == expected_sha, "V04 audio SHA-256 mismatch against original BYTEA")
    _req(bool(evidence_record.get("original_provider_transcript")), "V04 missing original_provider_transcript")
    _req("corrected_transcript" in evidence_record, "V04 corrected_transcript field missing (separate from original)")
    _req(evidence_record.get("original_bytes_mutated") is False, "V04 original evidence bytes were altered")
    if temporary_transcode_used:
        _req(original_bytes_preserved_after_transcode is True, "V04 temporary transcode mutated original bytes")

    for req_link in ("proposal_id", "terms_version", "terms_hash", "actor_id", "session_ref", "challenge_id", "prompt_snapshot", "outcome"):
        _req(bool(evidence_record.get(req_link)), f"V04 missing required evidence binding field {req_link!r}")
    _req(not evidence_record.get("raw_session_token"), "V04 raw session token forbidden in persisted evidence")
    _req(not evidence_record.get("public_evidence_url"), "V04 public evidence URL forbidden")
    _req(evidence_record.get("terminal_metadata_immutable") is True, "V04 terminal evidence metadata must be immutable")
    _req(cross_account_get_status in (403, 404), f"V04 cross-account evidence GET leaked HTTP {cross_account_get_status}")
    _req(over_limit_confirmation_status in (400, 413, 422), f"V04 >10s/>1MiB confirmation returned {over_limit_confirmation_status}")
    _req(truncated_or_bad_mime_status in (400, 415, 422), f"V04 bad MIME/truncated audio returned {truncated_or_bad_mime_status}")


def assert_v05_evidence_failure_and_replay_recovery(
    *,
    evidence_store_failure_status: int,
    commercial_mutations_on_evidence_failure: int,
    manual_fallback_status: int,
    stt_reinvoked_on_idempotent_replay: bool,
    failed_guard_recorded_outcome: str,
    failed_guard_stock_delta: int,
    unknown_outcome_after_db_error: str,
    reconciled_by_stable_action_key: bool,
) -> None:
    """V05/C07.1: Evidence failure fails closed on voice only; replay avoids re-STT; failed/unknown preserved honestly."""
    _req(evidence_store_failure_status >= 400, f"V05 evidence persistence failure did not fail closed ({evidence_store_failure_status})")
    _req(commercial_mutations_on_evidence_failure == 0, "V05 failed evidence store still mutated commercial state")
    _req(manual_fallback_status == 200, f"V05 manual fallback unavailable after voice evidence failure ({manual_fallback_status})")
    _req(not stt_reinvoked_on_idempotent_replay, "V05 idempotent replay must run BEFORE repeating STT")
    _req(failed_guard_recorded_outcome in ("FAILED", "STALE", "CONFLICT", "REJECTED"), f"V05 unexpected failed guard outcome {failed_guard_recorded_outcome!r}")
    _req(failed_guard_stock_delta == 0, "V05 failed commercial guard mutated stock")
    _req(
        unknown_outcome_after_db_error == "UNKNOWN" and reconciled_by_stable_action_key is True,
        "V05 transport/DB unknown outcome must reconcile via stable action key without blind retry",
    )


def assert_v06_voice_concurrency_and_reconciliation(
    *,
    simultaneous_agreements_committed: int,
    stock_before_kg: int,
    stock_after_kg: int,
    agreed_qty_kg: int,
    changed_terms_voice_status: int,
    historical_action_outcome: str,
    live_current_offer_state: str,
) -> None:
    """V06: Concurrent voice+manual approvals, lock-time term change, single stock decrement & honest state."""
    ag = _strict_int(simultaneous_agreements_committed, "simultaneous_agreements_committed")
    _req(ag <= 1, f"V06 simultaneous voice/manual approvals created {ag} agreements (>1)")
    _req(stock_after_kg == stock_before_kg - agreed_qty_kg, "V06 stock decrement mismatch")
    _req(changed_terms_voice_status in (409, 422), f"V06 changed terms under lock allowed voice status {changed_terms_voice_status}")
    _req(bool(historical_action_outcome) and bool(live_current_offer_state), "V06 must separate historical vs current offer state")


def assert_v07_browser_audio_hardware_lifecycle(
    *,
    mic_denied_manual_usable: bool,
    tts_stopped_before_capture: bool,
    overlapping_tts_and_mic: bool,
    background_mic_active: bool,
    tracks_stopped_on_account_switch: bool,
    tts_failure_canonical_text_visible: bool,
    simulated_waveform_used: bool,
) -> None:
    """V07: Hardware capture/TTS mutual exclusion, cancellation, track release on switch, real amplitude waveform."""
    _req(mic_denied_manual_usable, "V07 mic permission denial broke manual ReviewDialog flow")
    _req(tts_stopped_before_capture and not overlapping_tts_and_mic, "V07 TTS overlapped with confirmation recording")
    _req(not background_mic_active, "V07 background mic listening forbidden")
    _req(tracks_stopped_on_account_switch, "V07 media tracks remained active after account switch/logout")
    _req(tts_failure_canonical_text_visible, "V07 TTS failure hid canonical text")
    _req(not simulated_waveform_used, "V07 simulated/fake audio waveform forbidden")


HISTORY_VOICE_CASE_IDS: tuple[str, ...] = (
    "H01", "H02", "H03", "H04",
    "V01", "V02", "V03", "V04", "V05", "V06", "V07",
)


def run_history_voice_suite(config: TargetConfig) -> tuple[dict[str, Any], int]:
    """Fail-closed orchestrator for live H01-H04 + V01-V07 C1 execution."""
    recorder = SuiteRunRecorder(
        suite_name="c1_history_and_voice_auth",
        scope="C1_HISTORY_VOICE_AUTH",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=HISTORY_VOICE_CASE_IDS,
    )
    try:
        config.require_mutation_allowed()
        ident = UserSessionClient(config, label="history_voice_preflight").verify_target_identity()
        svc = ident.get("service") or ident.get("app")
        recorder.application_service = str(svc).strip() if svc else config.expected_service
    except BlockedExternalDependency as exc:
        for cid in HISTORY_VOICE_CASE_IDS:
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
        return recorder.summarize()

    for cid in HISTORY_VOICE_CASE_IDS:
        recorder.record_case(
            cid,
            "NOT_RUN",
            error="Awaiting confirmed C1 OpenAPI bindings for /wishu/history, /proposals/{id}/voice-challenge, and /voice-decision.",
        )
    return recorder.summarize()
