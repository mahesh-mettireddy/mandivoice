"""Wishu TurnRequest, ModelInterpretation, and Provider Gateway Resilience Contracts (C09/C10/G02/G09)."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import SuiteRunRecorder

MAX_TEXT_CHARS = 4000
MAX_AUDIO_SECONDS = 30.0
MAX_AUDIO_BYTES = 5 * 1024 * 1024
ALLOWED_AUDIO_MIMES = frozenset({"audio/webm", "audio/ogg", "audio/wav", "audio/mpeg", "audio/mp4"})
ALLOWED_INTERP_KEYS = frozenset({"intent", "target", "patches", "requested_tool", "ambiguity"})
FORBIDDEN_INTERP_KEYS = frozenset({"approved", "approve", "commit", "committed", "success", "authorized"})
ALLOWED_PROVIDER_ERRORS = frozenset({"TIMEOUT", "RATE_LIMIT", "UNAVAILABLE", "INVALID_SCHEMA", "REFUSAL", "INVALID_INPUT"})
RETRYABLE_PROVIDER_ERRORS = frozenset({"TIMEOUT", "RATE_LIMIT", "UNAVAILABLE", "INVALID_SCHEMA"})


class WishuProviderContractViolation(AssertionError):
    """Raised when Wishu turn schema, ambiguity/cancel CAS, or provider resilience policy fails."""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise WishuProviderContractViolation(msg)


def validate_turn_request_contract(payload: Mapping[str, Any]) -> None:
    """Enforce C09 TurnRequest XOR text/audio and strict size/MIME bounds."""
    mod = payload.get("modality")
    _req(mod in ("TEXT", "AUDIO"), f"WISHU-01 invalid modality: {mod!r}")
    has_text = payload.get("text") is not None
    has_audio = payload.get("upload_id") is not None or payload.get("audio_bytes") is not None
    _req(has_text ^ has_audio, "WISHU-01 TurnRequest requires strict XOR between text and audio input")
    _req(not payload.get("audio_url"), "WISHU-01 arbitrary external audio URLs forbidden")

    if mod == "TEXT":
        _req(has_text and isinstance(payload["text"], str), "WISHU-01 TEXT modality requires string text")
        _req(len(payload["text"]) <= MAX_TEXT_CHARS, f"WISHU-01 text > {MAX_TEXT_CHARS} Unicode chars")
    else:
        _req(has_audio, "WISHU-01 AUDIO modality requires upload_id or audio_bytes")
        mime = str(payload.get("mime_type", "")).casefold()
        _req(mime in ALLOWED_AUDIO_MIMES, f"WISHU-01 unsupported audio MIME: {mime!r}")
        dur = payload.get("audio_duration_s", 0.0)
        size = payload.get("audio_size_bytes", 0)
        _req(not isinstance(dur, bool) and 0 < float(dur) <= MAX_AUDIO_SECONDS, f"WISHU-01 audio duration out of (0, {MAX_AUDIO_SECONDS}]s")
        _req(not isinstance(size, bool) and isinstance(size, int) and 0 < size <= MAX_AUDIO_BYTES, f"WISHU-01 audio bytes out of (0, {MAX_AUDIO_BYTES}]")


def validate_model_interpretation_contract(
    payload: Mapping[str, Any],
    *,
    tools_called_this_turn: Sequence[str] = (),
) -> None:
    """Enforce C09 ModelInterpretation strict discriminated union (additionalProperties=false)."""
    keys = set(payload.keys())
    forbidden_present = keys & FORBIDDEN_INTERP_KEYS
    _req(not forbidden_present, f"WISHU-01 forbidden execution attributes in interpretation: {sorted(forbidden_present)}")
    extra = keys - ALLOWED_INTERP_KEYS
    _req(not extra, f"WISHU-01 additional properties forbidden in ModelInterpretation: {sorted(extra)}")
    _req(len(tools_called_this_turn) <= 3, f"WISHU-01 exceeded max 3 tools per turn: {len(tools_called_this_turn)}")


def assert_clarification_defaults_and_turn_lifecycle(
    *,
    turn_result: Mapping[str, Any],
    profile_defaults_applied: Sequence[Mapping[str, Any]],
    multi_commodity_inserted_count: int | None = None,
    multi_commodity_expected_count: int | None = None,
) -> None:
    _req(isinstance(turn_result.get("turn_count"), int) and turn_result["turn_count"] >= 1, "WISHU-02 turn_count missing")
    _req(
        not isinstance(turn_result.get("elapsed_ms"), bool)
        and isinstance(turn_result.get("elapsed_ms"), (int, float))
        and turn_result["elapsed_ms"] >= 0,
        "WISHU-02 elapsed_ms must be measured separately and nonnegative",
    )
    for item in profile_defaults_applied:
        _req(
            item.get("origin") == "CONFIRMED_PROFILE" and item.get("visible_in_review") is True,
            f"WISHU-02 applied default missing visible CONFIRMED_PROFILE provenance: {item!r}",
        )
    if multi_commodity_expected_count is not None and multi_commodity_inserted_count is not None:
        _req(
            multi_commodity_inserted_count in (0, multi_commodity_expected_count),
            f"WISHU-02 compound multi-commodity partial insert forbidden: inserted {multi_commodity_inserted_count}/{multi_commodity_expected_count}",
        )


def assert_provider_resilience_contract(
    *,
    provider_config: Mapping[str, Any],
    error_category: str,
    attempts_made: int,
    fallback_invoked_on_refusal_or_ambiguity: bool,
    tts_failure_turn_result: Mapping[str, Any] | None = None,
    health_ready_status_when_ai_disabled: int = 200,
) -> None:
    """Validate C10/B14/B15 provider retry caps, error taxonomy, TTS fallback, and core independence."""
    _req(provider_config.get("thinking_level") == "LOW", "WISHU-03 thinking_level must be explicit LOW")
    _req(provider_config.get("max_attempts") == 2, f"WISHU-03 max_attempts must be 2, got {provider_config.get('max_attempts')!r}")
    _req(float(provider_config.get("turn_deadline_s", 99)) <= 20.0, "WISHU-03 turn_deadline_s exceeds 20s cap")
    _req(float(provider_config.get("llm_deadline_s", 99)) <= 12.0, "WISHU-03 llm_deadline_s exceeds 12s cap")
    _req(error_category in ALLOWED_PROVIDER_ERRORS, f"WISHU-03 unmapped provider error category: {error_category!r}")
    _req(attempts_made <= 2, f"WISHU-03 attempts_made={attempts_made} exceeds cap 2")
    if error_category not in RETRYABLE_PROVIDER_ERRORS:
        _req(attempts_made <= 1 and not fallback_invoked_on_refusal_or_ambiguity, "WISHU-03 refusal/invalid input must never retry or fallback")
    if tts_failure_turn_result is not None:
        _req(
            tts_failure_turn_result.get("speech_status") == "FAILED"
            and bool(tts_failure_turn_result.get("canonical_text")),
            "WISHU-03 TTS failure must still return canonical written text",
        )
    _req(health_ready_status_when_ai_disabled == 200, "WISHU-03 optional AI disabled broke /health/ready")


def run_wishu_provider_suite(config: TargetConfig) -> tuple[dict[str, Any], int]:
    case_ids = ("OBL_WISHU_01", "OBL_WISHU_02", "OBL_WISHU_03")
    recorder = SuiteRunRecorder(
        suite_name="c1_wishu_providers",
        scope="C1_WISHU_PROVIDERS",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=case_ids,
    )
    try:
        config.require_mutation_allowed()
        UserSessionClient(config, label="wishu_preflight").verify_target_identity()
    except BlockedExternalDependency as exc:
        for cid in case_ids:
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
        return recorder.summarize()

    for cid in case_ids:
        recorder.record_case(
            cid,
            "NOT_RUN",
            error="Awaiting running C1 Wishu harness / fault-injection test seam (zero paid provider calls).",
        )
    return recorder.summarize()
