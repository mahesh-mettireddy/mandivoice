"""Wishu TurnRequest, ModelInterpretation, and Provider Gateway Resilience Contracts (C09/C10/G02/G09)."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from verification.integration.auth_api_suite import (
    BUYER_ALLOWED_TOOLS,
    FORBIDDEN_WISHU_TOOLS,
    SELLER_ALLOWED_TOOLS,
)
from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import SuiteRunRecorder
from verification.voice.evaluator import verify_source_quote_nfc

MAX_TEXT_CHARS = 4000
MAX_AUDIO_SECONDS = 30.0
MAX_AUDIO_BYTES = 5 * 1024 * 1024
ALLOWED_AUDIO_MIMES = frozenset({"audio/webm", "audio/ogg", "audio/wav", "audio/mpeg", "audio/mp4"})
ALLOWED_INTENTS = frozenset(
    {"INFORMATION", "CREATE_DRAFT", "PATCH_DRAFT", "PREVIEW", "PREPARE_REVIEW", "CLARIFY", "UNSUPPORTED"}
)
ALLOWED_INTERP_KEYS = frozenset({"intent", "target", "patches", "requested_tool", "ambiguity"})
FORBIDDEN_INTERP_KEYS = frozenset({"approved", "approve", "commit", "committed", "success", "authorized"})
ALLOWED_PATCH_OPS = frozenset({"SET", "CLEAR"})
ALLOWED_PROVIDER_ERRORS = frozenset({"TIMEOUT", "RATE_LIMIT", "UNAVAILABLE", "INVALID_SCHEMA", "REFUSAL", "INVALID_INPUT"})
RETRYABLE_PROVIDER_ERRORS = frozenset({"TIMEOUT", "RATE_LIMIT", "UNAVAILABLE", "INVALID_SCHEMA"})
ALL_ROLE_ALLOWED_TOOLS = SELLER_ALLOWED_TOOLS | BUYER_ALLOWED_TOOLS


class WishuProviderContractViolation(AssertionError):
    """Raised when Wishu turn schema, ambiguity/cancel CAS, or provider resilience policy fails."""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise WishuProviderContractViolation(msg)


def _strict_int(val: Any, name: str, *, min_value: int = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < min_value:
        raise WishuProviderContractViolation(f"{name}: expected int >= {min_value}, got {val!r}")
    return val


def _strict_finite_num(val: Any, name: str, *, gt_zero: bool = False, min_zero: bool = True) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise WishuProviderContractViolation(f"{name}: expected finite number, got {val!r}")
    f = float(val)
    if gt_zero and f <= 0.0:
        raise WishuProviderContractViolation(f"{name}: expected > 0, got {f!r}")
    if min_zero and f < 0.0:
        raise WishuProviderContractViolation(f"{name}: expected >= 0, got {f!r}")
    return f


def validate_turn_request_contract(payload: Mapping[str, Any]) -> None:
    """Enforce C09 TurnRequest strict text/audio XOR, MIME, and exact size/duration boundaries."""
    mod = payload.get("modality")
    _req(mod in ("TEXT", "AUDIO"), f"WISHU-01 invalid modality: {mod!r}")
    has_text = payload.get("text") is not None
    has_audio = payload.get("upload_id") is not None or payload.get("audio_bytes") is not None
    _req(has_text ^ has_audio, "WISHU-01 TurnRequest requires strict XOR between text and audio input")
    _req(not payload.get("audio_url"), "WISHU-01 arbitrary external audio URLs forbidden")

    if mod == "TEXT":
        _req(has_text and isinstance(payload["text"], str), "WISHU-01 TEXT modality requires string text")
        _req(bool(payload["text"].strip()), "WISHU-01 empty/whitespace-only text input rejected")
        _req(len(payload["text"]) <= MAX_TEXT_CHARS, f"WISHU-01 text > {MAX_TEXT_CHARS} Unicode chars")
    else:
        _req(has_audio, "WISHU-01 AUDIO modality requires upload_id or audio_bytes")
        mime = payload.get("mime_type")
        _req(isinstance(mime, str) and mime.strip().casefold() in ALLOWED_AUDIO_MIMES, f"WISHU-01 unsupported audio MIME: {mime!r}")
        dur = _strict_finite_num(payload.get("audio_duration_s"), "audio_duration_s", gt_zero=True)
        _req(dur <= MAX_AUDIO_SECONDS, f"WISHU-01 audio_duration_s {dur} > {MAX_AUDIO_SECONDS}s")
        size = _strict_int(payload.get("audio_size_bytes"), "audio_size_bytes", min_value=1)
        _req(size <= MAX_AUDIO_BYTES, f"WISHU-01 audio_size_bytes {size} > {MAX_AUDIO_BYTES}")


def validate_model_interpretation_contract(
    payload: Mapping[str, Any],
    *,
    tools_called_this_turn: Sequence[str] = (),
    source_transcript: str | None = None,
) -> None:
    """Enforce frozen C09 ModelInterpretation discriminated union (additionalProperties=false)."""
    _req(isinstance(payload, Mapping) and bool(payload), "WISHU-01 empty ModelInterpretation rejected")
    keys = set(payload.keys())
    forbidden_present = keys & FORBIDDEN_INTERP_KEYS
    _req(not forbidden_present, f"WISHU-01 forbidden execution attributes in interpretation: {sorted(forbidden_present)}")
    extra = keys - ALLOWED_INTERP_KEYS
    _req(not extra, f"WISHU-01 additional properties forbidden in ModelInterpretation: {sorted(extra)}")
    _req(len(tools_called_this_turn) <= 3, f"WISHU-01 exceeded max 3 tools per turn: {len(tools_called_this_turn)}")

    intent = payload.get("intent")
    _req(isinstance(intent, str) and intent in ALLOWED_INTENTS, f"WISHU-01 invalid/missing intent: {intent!r}")

    target = payload.get("target")
    if intent in ("CREATE_DRAFT", "PATCH_DRAFT", "PREVIEW", "PREPARE_REVIEW"):
        _req(
            isinstance(target, Mapping)
            and isinstance(target.get("kind"), str)
            and bool(target["kind"].strip()),
            f"WISHU-01 intent {intent!r} requires typed target {{kind, id?}}",
        )
    elif target is not None:
        _req(
            isinstance(target, Mapping) and isinstance(target.get("kind"), str) and bool(target["kind"].strip()),
            "WISHU-01 target must be {kind, id?} with non-empty string kind",
        )

    patches = payload.get("patches", [])
    _req(isinstance(patches, list), "WISHU-01 patches must be a list when present")
    if intent in ("CREATE_DRAFT", "PATCH_DRAFT"):
        _req(len(patches) >= 1, f"WISHU-01 {intent!r} requires at least one grounded patch")
    elif intent in ("INFORMATION", "UNSUPPORTED", "CLARIFY"):
        _req(len(patches) == 0, f"WISHU-01 {intent!r} must not emit mutation patches")

    seen_patch_fields: dict[str, tuple[str, Any]] = {}
    for idx, p in enumerate(patches):
        _req(isinstance(p, Mapping), f"WISHU-01 patches[{idx}] must be an object")
        fld = p.get("field")
        op = p.get("op")
        quote = p.get("source_quote")
        _req(isinstance(fld, str) and bool(fld.strip()), f"WISHU-01 patches[{idx}].field required")
        _req(op in ALLOWED_PATCH_OPS, f"WISHU-01 patches[{idx}].op invalid: {op!r}")
        _req(isinstance(quote, str) and bool(quote.strip()), f"WISHU-01 patches[{idx}].source_quote required for grounding")
        if op == "SET":
            _req("proposed_value" in p and p["proposed_value"] is not None, f"WISHU-01 SET patch[{idx}] requires proposed_value")
        else:
            _req(p.get("proposed_value") is None, f"WISHU-01 CLEAR patch[{idx}] must have null proposed_value")
        if fld in seen_patch_fields:
            raise WishuProviderContractViolation(f"WISHU-01 duplicate/contradictory patches targeting field {fld!r}")
        seen_patch_fields[fld] = (str(op), p.get("proposed_value"))
        if source_transcript is not None:
            qres = verify_source_quote_nfc(source_transcript, quote, occurrence=p.get("occurrence"))
            _req(qres.ok, f"WISHU-01 patches[{idx}] source_quote grounding failed: {qres.reason}")

    amb = payload.get("ambiguity")
    if intent == "CLARIFY":
        _req(isinstance(amb, Mapping), "WISHU-01 CLARIFY intent requires non-null ambiguity object")
        _req(isinstance(amb.get("field"), str) and bool(amb["field"].strip()), "WISHU-01 ambiguity.field required")
        _req(isinstance(amb.get("reason"), str) and len(amb["reason"].strip()) >= 3, "WISHU-01 ambiguity.reason required")
    elif amb is not None:
        if intent in ("CREATE_DRAFT", "PATCH_DRAFT", "PREPARE_REVIEW"):
            raise WishuProviderContractViolation(
                f"WISHU-01 unresolved ambiguity cannot accompany actionable mutation intent {intent!r}"
            )

    req_tool = payload.get("requested_tool")
    if req_tool is not None:
        if isinstance(req_tool, str):
            tname = req_tool.strip()
        elif isinstance(req_tool, Mapping):
            tname = str(req_tool.get("name", "")).strip()
        else:
            raise WishuProviderContractViolation("WISHU-01 requested_tool must be tool name or {name, args}")
        _req(tname not in FORBIDDEN_WISHU_TOOLS, f"WISHU-01 forbidden tool requested: {tname!r}")
        _req(tname in ALL_ROLE_ALLOWED_TOOLS, f"WISHU-01 unknown/unlisted requested_tool: {tname!r}")


def assert_clarification_defaults_and_turn_lifecycle(
    *,
    turn_result: Mapping[str, Any],
    profile_defaults_applied: Sequence[Mapping[str, Any]],
    multi_commodity_inserted_count: int | None = None,
    multi_commodity_expected_count: int | None = None,
) -> None:
    _strict_int(turn_result.get("turn_count"), "turn_count", min_value=1)
    _strict_finite_num(turn_result.get("elapsed_ms"), "elapsed_ms", gt_zero=False, min_zero=True)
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
    latency_ms: float | int | None = None,
    tts_failure_turn_result: Mapping[str, Any] | None = None,
    tts_success_turn_result: Mapping[str, Any] | None = None,
    health_ready_status_when_ai_disabled: int = 200,
) -> None:
    """Validate D02/C10/P02/WISHU-03 Google-only runtime, capability pinning, retry caps, deadlines & fallback."""
    thinking_supported = provider_config.get("thinking_supported", True)
    _req(isinstance(thinking_supported, bool), "WISHU-03 thinking_supported must be bool when provided")
    if not thinking_supported:
        _req(
            provider_config.get("thinking_level") is None,
            "WISHU-03 thinking_level must be omitted/null when active model does not support thinking",
        )
    else:
        _req(provider_config.get("thinking_level") == "LOW", "WISHU-03 thinking_level must be explicit LOW when supported")

    max_att = _strict_int(provider_config.get("max_attempts"), "max_attempts", min_value=1)
    _req(max_att <= 2, f"WISHU-03 max_attempts {max_att} > 2")
    turn_dl = _strict_finite_num(provider_config.get("turn_deadline_s"), "turn_deadline_s", gt_zero=True)
    llm_dl = _strict_finite_num(provider_config.get("llm_deadline_s"), "llm_deadline_s", gt_zero=True)
    _req(turn_dl <= 20.0, f"WISHU-03 turn_deadline_s {turn_dl} exceeds 20s cap")
    _req(llm_dl <= 12.0 and llm_dl <= turn_dl, f"WISHU-03 llm_deadline_s {llm_dl} invalid against cap 12s / turn_deadline")

    if "llm_provider" in provider_config:
        _req(
            str(provider_config["llm_provider"]).strip().casefold() in ("google", "google_genai", "vertex_ai"),
            f"WISHU-03/P02 Google-only runtime forbids llm_provider={provider_config['llm_provider']!r}",
        )
    if "stt_provider" in provider_config:
        _req(
            str(provider_config["stt_provider"]).strip().casefold() == "google",
            f"WISHU-03/P02 Google-only runtime forbids non-Google stt_provider={provider_config['stt_provider']!r}",
        )
    if "tts_provider" in provider_config:
        _req(
            str(provider_config["tts_provider"]).strip().casefold() == "google",
            f"WISHU-03/P02 tts_provider must be 'google', got {provider_config['tts_provider']!r}",
        )
    _req(not provider_config.get("local_inference_enabled", False), "WISHU-03 local model inference forbidden in C1")
    for forbidden_flag in ("aws_adapter_enabled", "bedrock_enabled", "wispr_enabled", "external_tracing_enabled"):
        _req(
            not provider_config.get(forbidden_flag, False),
            f"WISHU-03/P01 prohibited non-Google/external adapter active: {forbidden_flag}=True",
        )

    _req(error_category in ALLOWED_PROVIDER_ERRORS, f"WISHU-03 unmapped provider error category: {error_category!r}")
    att = _strict_int(attempts_made, "attempts_made", min_value=0)
    _req(att <= max_att, f"WISHU-03 attempts_made={att} exceeds max_attempts={max_att}")
    if latency_ms is not None:
        _strict_finite_num(latency_ms, "latency_ms", gt_zero=False, min_zero=True)

    if error_category not in RETRYABLE_PROVIDER_ERRORS:
        _req(att <= 1 and not fallback_invoked_on_refusal_or_ambiguity, "WISHU-03 refusal/invalid input must never retry or fallback")
    if tts_failure_turn_result is not None:
        _req(
            tts_failure_turn_result.get("speech_status") == "FAILED"
            and bool(tts_failure_turn_result.get("canonical_text")),
            "WISHU-03 TTS failure must still return canonical written text",
        )
    if tts_success_turn_result is not None and tts_success_turn_result.get("speech_status") == "AVAILABLE":
        _req(
            bool(tts_success_turn_result.get("audio_ref") or tts_success_turn_result.get("audio_bytes")),
            "WISHU-03 speech_status=AVAILABLE without actual audio reference rejected (no fabricated TTS)",
        )
    _req(health_ready_status_when_ai_disabled == 200, "WISHU-03 optional AI disabled broke /health/ready")


def assert_p02_google_provider_capability(
    preflight_evidence: Mapping[str, Any],
) -> None:
    """P02/D02: Require actual verified Google model_id, API/SDK, region, entitlement, structured schema & latencies."""
    for req_str in ("model_id", "api_name", "sdk_name", "region"):
        val = preflight_evidence.get(req_str)
        _req(isinstance(val, str) and bool(val.strip()), f"P02 missing actual verified {req_str!r}")
    _req(preflight_evidence.get("entitlement_verified") is True, "P02 provider capability claims require entitlement_verified=True")
    _req(preflight_evidence.get("structured_output_verified") is True, "P02 preflight must verify structured output schema")
    samples = _strict_int(preflight_evidence.get("sample_count"), "sample_count", min_value=1)
    _req(samples >= 1, "P02 sample_count must be >= 1")
    _strict_finite_num(preflight_evidence.get("latency_p50_ms"), "latency_p50_ms", gt_zero=False)
    _strict_finite_num(preflight_evidence.get("latency_p95_ms"), "latency_p95_ms", gt_zero=False)
    _req(preflight_evidence.get("fabricated_claims") is not True, "P02 speculative/fabricated claims forbidden")


def run_wishu_provider_suite(config: TargetConfig, *, driver=None) -> tuple[dict[str, Any], int]:
    case_ids = ("OBL_WISHU_01", "OBL_WISHU_02", "OBL_WISHU_03", "P02")
    recorder = SuiteRunRecorder(
        suite_name="c1_wishu_providers",
        scope="C1_WISHU_PROVIDERS",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=case_ids,
    )
    try:
        config.require_mutation_allowed()
        ident = UserSessionClient(config, label="wishu_preflight").verify_target_identity()
        svc = ident.get("service") or ident.get("app")
        recorder.application_service = str(svc).strip() if svc else config.expected_service
    except BlockedExternalDependency as exc:
        for cid in case_ids:
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
        return recorder.summarize()

    if driver is not None:
        from . import live_wishu
        if driver.config != config:
            raise ValueError("Wishu suite target mismatch")
        return live_wishu.run(driver, recorder, case_ids)

    for cid in case_ids:
        recorder.record_case(
            cid,
            "NOT_RUN",
            error="Awaiting running C1 Wishu harness / fault-injection test seam (zero paid provider calls).",
        )
    return recorder.summarize()
