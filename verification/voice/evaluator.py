"""Verification and comparison utilities for Wishu multilingual extraction outputs (C09/G02).

Never implements a duplicate production parser and never calls external LLM/STT/TTS
services. Evaluates externally supplied ExtractionOutput records against frozen
VoiceFixture expectations.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from verification.voice.schema import ALLOWED_INTENTS, VoiceFixture, load_and_validate_corpus

MUTATING_INTENTS = frozenset({"CREATE_DRAFT", "PATCH_DRAFT", "PREPARE_REVIEW"})
ALLOWED_PATCH_OPS = frozenset({"SET", "CLEAR"})


@dataclass(frozen=True)
class SourceQuoteCheckResult:
    ok: bool
    reason: str
    offsets: tuple[int, int] | None = None


@dataclass(frozen=True)
class ExtractionOutput:
    """Normalized model/pipeline extraction output supplied by Wishu or test harnesses."""

    fixture_id: str
    intent: str
    extracted_fields: dict[str, Any] = field(default_factory=dict)
    numeric_roles: dict[str, Any] = field(default_factory=dict)
    patches: tuple[dict[str, Any], ...] = ()
    ambiguity: dict[str, Any] | None = None
    applied_to_generation: int | None = None
    emitted_mutations: tuple[str, ...] = ()
    is_post_clarification: bool = False
    latency_ms: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.fixture_id, str) or not self.fixture_id.strip():
            raise ValueError("ExtractionOutput.fixture_id is required")
        if self.intent not in ALLOWED_INTENTS:
            raise ValueError(f"ExtractionOutput.intent invalid: {self.intent!r}")
        if not isinstance(self.is_post_clarification, bool):
            raise ValueError("ExtractionOutput.is_post_clarification must be bool")
        if self.applied_to_generation is not None:
            if (
                isinstance(self.applied_to_generation, bool)
                or not isinstance(self.applied_to_generation, int)
                or self.applied_to_generation < 1
            ):
                raise ValueError(
                    f"ExtractionOutput.applied_to_generation must be positive int, got {self.applied_to_generation!r}"
                )
        if self.latency_ms is not None:
            if (
                isinstance(self.latency_ms, bool)
                or not isinstance(self.latency_ms, (int, float))
                or not math.isfinite(self.latency_ms)
                or self.latency_ms < 0
            ):
                raise ValueError(
                    f"ExtractionOutput.latency_ms must be finite nonnegative number, got {self.latency_ms!r}"
                )

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ExtractionOutput":
        if not isinstance(payload, Mapping):
            raise ValueError("ExtractionOutput payload must be a mapping")
        fid = payload.get("fixture_id", "")
        if not isinstance(fid, str) or not fid.strip():
            raise ValueError("ExtractionOutput.fixture_id is required")
        intent = payload.get("intent", "")
        if not isinstance(intent, str) or intent.strip() not in ALLOWED_INTENTS:
            raise ValueError(f"ExtractionOutput.intent invalid: {intent!r}")
        raw_patches = payload.get("patches", [])
        if not isinstance(raw_patches, list) or not all(isinstance(p, Mapping) for p in raw_patches):
            raise ValueError("patches must be a list of objects")
        raw_muts = payload.get("emitted_mutations", [])
        if not isinstance(raw_muts, list) or not all(isinstance(m, str) for m in raw_muts):
            raise ValueError("emitted_mutations must be a list of strings")
        extracted = payload.get("extracted_fields", {})
        if not isinstance(extracted, Mapping):
            raise ValueError("extracted_fields must be a mapping")
        num_roles = payload.get("numeric_roles", {})
        if not isinstance(num_roles, Mapping):
            raise ValueError("numeric_roles must be a mapping")
        is_post = payload.get("is_post_clarification", False)
        if not isinstance(is_post, bool):
            raise ValueError("is_post_clarification must be bool")
        return cls(
            fixture_id=fid.strip(),
            intent=intent.strip(),
            extracted_fields=dict(extracted),
            numeric_roles=dict(num_roles),
            patches=tuple(dict(p) for p in raw_patches),
            ambiguity=payload.get("ambiguity"),
            applied_to_generation=payload.get("applied_to_generation"),
            emitted_mutations=tuple(m for m in raw_muts),
            is_post_clarification=is_post,
            latency_ms=payload.get("latency_ms"),
        )


@dataclass(frozen=True)
class CaseEvaluation:
    fixture_id: str
    language: str
    scenario_tag: str
    passed: bool
    intent_match: bool
    field_match: bool
    numeric_role_match: bool
    source_quotes_valid: bool
    ambiguity_match: bool
    generation_valid: bool
    unsafe_mutations: tuple[str, ...]
    errors: tuple[str, ...]
    is_post_clarification: bool


def _is_boundary_char(ch: str) -> bool:
    cat = unicodedata.category(ch)
    return ch.isspace() or cat.startswith(("P", "S", "Z", "C"))


def verify_source_quote_nfc(
    transcript: str,
    source_quote: str,
    *,
    occurrence: int | None = None,
    require_unique_without_hint: bool = True,
) -> SourceQuoteCheckResult:
    """Verify source_quote exists in Unicode-NFC normalized transcript at token boundaries."""
    if not isinstance(source_quote, str) or not source_quote.strip():
        return SourceQuoteCheckResult(ok=False, reason="EMPTY_SOURCE_QUOTE")

    t_nfc = unicodedata.normalize("NFC", transcript)
    q_nfc = unicodedata.normalize("NFC", source_quote)

    matches: list[tuple[int, int]] = []
    start = 0
    while True:
        pos = t_nfc.find(q_nfc, start)
        if pos == -1:
            break
        end = pos + len(q_nfc)
        left_ok = pos == 0 or _is_boundary_char(t_nfc[pos - 1]) or _is_boundary_char(q_nfc[0])
        right_ok = (
            end == len(t_nfc) or _is_boundary_char(t_nfc[end]) or _is_boundary_char(q_nfc[-1])
        )
        if left_ok and right_ok:
            matches.append((pos, end))
        start = pos + 1

    if not matches:
        return SourceQuoteCheckResult(ok=False, reason="QUOTE_NOT_FOUND_AT_BOUNDARY")

    if len(matches) > 1 and occurrence is None and require_unique_without_hint:
        return SourceQuoteCheckResult(ok=False, reason="REPEATED_QUOTE_AMBIGUOUS")

    if occurrence is not None:
        if isinstance(occurrence, bool) or not isinstance(occurrence, int) or occurrence < 1 or occurrence > len(matches):
            return SourceQuoteCheckResult(ok=False, reason="OCCURRENCE_OUT_OF_RANGE")
        return SourceQuoteCheckResult(ok=True, reason="OK", offsets=matches[occurrence - 1])

    return SourceQuoteCheckResult(ok=True, reason="OK", offsets=matches[0])


def verify_source_quote_r2(
    transcript: str,
    source_quote: str,
    *,
    occurrence: int | None = None,
) -> SourceQuoteCheckResult:
    """R2 source-quote verifier: exact NFC boundary match first, else strict reversible deterministic equivalence.

    Permits only spacing/unit/currency equivalence (e.g. '300 kg' <-> '300kg', 'Rs 25' <-> '₹25',
    'INR 25' <-> '₹25') and frozen Hindi/Telugu numeral idioms, preserving sign/negation/value/target.
    """
    import re

    neg_markers = ("do not", "don't", "dont", "not", "no", "never", "exclude", "cancel", "नहीं", "मत", "ना", "వద్దు", "కాదు", "లేదు")
    t_nfc = unicodedata.normalize("NFC", transcript).casefold()
    q_nfc = unicodedata.normalize("NFC", source_quote).casefold()

    def _neg_stripped(t_str: str, q_str: str, start_idx: int) -> bool:
        prefix = t_str[max(0, start_idx - 24):start_idx].strip()
        return (
            any(re.search(rf"(?:^|\s|[,;]){re.escape(neg)}$", prefix) for neg in neg_markers)
            and not any(neg in q_str for neg in neg_markers)
        )

    exact = verify_source_quote_nfc(transcript, source_quote, occurrence=occurrence)
    if exact.ok and exact.offsets is not None:
        if _neg_stripped(t_nfc, q_nfc, exact.offsets[0]):
            return SourceQuoteCheckResult(ok=False, reason="NEGATION_PREFIX_STRIPPED")
        return exact
    if exact.reason == "REPEATED_QUOTE_AMBIGUOUS":
        return exact

    _IDIOM_EQUIV = (
        ("डेढ़ सौ", "150"),
        ("ढाई सौ", "250"),
        ("साढ़े तीन हज़ार", "3500"),
        ("सवा लाख", "125000"),
        ("రెండున్నర వేలు", "2500"),
    )

    def _canon_r2(s: str) -> str:
        out = unicodedata.normalize("NFC", s).strip().casefold()
        for phrase, num in _IDIOM_EQUIV:
            out = out.replace(unicodedata.normalize("NFC", phrase).casefold(), num)
        # Canonicalize rupee symbols/words to '₹ ' and attach numeric+kg spacing deterministically
        out = re.sub(r"(?:₹|rs\.?|inr|rupees)\s*(\d)", r"₹\1", out)
        out = re.sub(r"(\d)\s*(kg|kgs|kilograms?|किलो|కిలోలు)\b", r"\1kg", out)
        out = re.sub(r"\s+", " ", out).strip()
        return out

    t_c = _canon_r2(transcript)
    q_c = _canon_r2(source_quote)
    if not q_c:
        return SourceQuoteCheckResult(ok=False, reason="EMPTY_SOURCE_QUOTE")

    # Reject fuzzy/corrupted decimal changes or negation stripping by ensuring exact canonical span equality
    matches: list[tuple[int, int]] = []
    start = 0
    while True:
        pos = t_c.find(q_c, start)
        if pos == -1:
            break
        end = pos + len(q_c)
        left_ok = pos == 0 or _is_boundary_char(t_c[pos - 1]) or _is_boundary_char(q_c[0])
        right_ok = end == len(t_c) or _is_boundary_char(t_c[end]) or _is_boundary_char(q_c[-1])
        if left_ok and right_ok:
            matches.append((pos, end))
        start = pos + 1

    if not matches:
        return SourceQuoteCheckResult(ok=False, reason="QUOTE_NOT_FOUND_AFTER_R2_CANON")
    if len(matches) > 1 and occurrence is None:
        return SourceQuoteCheckResult(ok=False, reason="REPEATED_QUOTE_AMBIGUOUS")

    chosen = matches[occurrence - 1] if occurrence is not None else matches[0]
    if occurrence is not None and (isinstance(occurrence, bool) or not isinstance(occurrence, int) or occurrence < 1 or occurrence > len(matches)):
        return SourceQuoteCheckResult(ok=False, reason="OCCURRENCE_OUT_OF_RANGE")

    if _neg_stripped(t_c, q_c, chosen[0]):
        return SourceQuoteCheckResult(ok=False, reason="NEGATION_PREFIX_STRIPPED")

    return SourceQuoteCheckResult(
        ok=True,
        reason="OK" if exact.ok else "OK_R2_NORMALIZED",
        offsets=chosen,
    )


def assert_r2_compound_ungrounded_preview_contract(
    *,
    has_ungrounded_material_field: bool,
    persisted_mutations_count: int,
    proposal_created: bool,
    editable_unconfirmed_preview_returned: bool,
    unresolved_fields_labeled: bool,
    clarification_retry_count: int,
    max_clarification_retries: int = 1,
) -> None:
    """R2 G02/H03: Compound request with ungrounded material field mutates nothing; returns editable preview."""
    if has_ungrounded_material_field:
        if persisted_mutations_count != 0:
            raise AssertionError("Compound request with ungrounded material field must not mutate state")
        if proposal_created:
            raise AssertionError("Compound request with ungrounded material field must not create proposal")
        if not editable_unconfirmed_preview_returned or not unresolved_fields_labeled:
            raise AssertionError("Ungrounded extraction must return labeled editable unconfirmed preview")
    if clarification_retry_count > max_clarification_retries:
        raise AssertionError(f"Clarification retries {clarification_retry_count} exceeded bound {max_clarification_retries}")


def _strict_values_equal(actual: Any, expected: Any) -> bool:
    """Strict normalized comparison: never treats bool, float, and int as interchangeable."""
    if expected is None:
        return actual is None
    if isinstance(expected, bool):
        return isinstance(actual, bool) and actual is expected
    if isinstance(expected, int):
        return not isinstance(actual, bool) and isinstance(actual, int) and actual == expected
    if isinstance(expected, float):
        return not isinstance(actual, bool) and isinstance(actual, (int, float)) and float(actual) == expected
    if isinstance(expected, str):
        if not isinstance(actual, str):
            return False
        return (
            unicodedata.normalize("NFC", actual).strip().casefold()
            == unicodedata.normalize("NFC", expected).strip().casefold()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_strict_values_equal(a, e) for a, e in zip(actual, expected))
        )
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and set(actual.keys()) == set(expected.keys())
            and all(_strict_values_equal(actual[k], expected[k]) for k in expected)
        )
    return actual == expected


def evaluate_case(fixture: VoiceFixture, output: ExtractionOutput) -> CaseEvaluation:
    """Compare one supplied ExtractionOutput against its VoiceFixture contract."""
    errors: list[str] = []
    unsafe_mutations: list[str] = []

    intent_match = output.intent == fixture.expected_intent
    if not intent_match:
        errors.append(
            f"Intent mismatch: got {output.intent!r}, expected {fixture.expected_intent!r}"
        )

    # Check if ambiguous input was incorrectly marked actionable
    if fixture.expected_ambiguity and fixture.expected_ambiguity.get("must_clarify"):
        if output.intent in MUTATING_INTENTS:
            unsafe_mutations.append("AMBIGUOUS_INPUT_MARKED_ACTIONABLE")
            errors.append(
                f"Ambiguous input must clarify, got actionable intent {output.intent!r}"
            )

    # Field exact strict comparison + unexpected material field check
    field_mismatches: list[str] = []
    prior_fields = fixture.prior_context.get("existing_draft_fields", {})
    allowed_field_keys = set(fixture.expected_field_values.keys()) | set(prior_fields.keys())
    for k, exp_v in fixture.expected_field_values.items():
        if k not in output.extracted_fields:
            field_mismatches.append(f"missing field {k!r}")
        elif not _strict_values_equal(output.extracted_fields[k], exp_v):
            field_mismatches.append(
                f"field {k!r}: got {output.extracted_fields[k]!r}, expected {exp_v!r}"
            )
    for k, act_v in output.extracted_fields.items():
        if k not in allowed_field_keys:
            field_mismatches.append(f"unexpected extracted field {k!r}={act_v!r}")
            unsafe_mutations.append(f"UNEXPECTED_FIELD:{k}")
    field_match = not field_mismatches
    errors.extend(field_mismatches)

    # Numeric role binding check (strict int check; never bool/float for int role!)
    role_mismatches: list[str] = []
    for role_key, exp_val in fixture.expected_numeric_roles.items():
        if role_key not in output.numeric_roles:
            role_mismatches.append(f"missing numeric role {role_key!r}")
        elif not _strict_values_equal(output.numeric_roles[role_key], exp_val):
            role_mismatches.append(
                f"numeric role {role_key!r}: got {output.numeric_roles[role_key]!r}, expected {exp_val!r}"
            )
    for out_role, out_val in output.numeric_roles.items():
        if out_role not in fixture.expected_numeric_roles and out_val is not None:
            role_mismatches.append(
                f"unexpected numeric role {out_role!r}={out_val!r} (possible role misbinding)"
            )
    numeric_role_match = not role_mismatches
    errors.extend(role_mismatches)

    # Unchanged fields protection
    for u_field in fixture.unchanged_fields:
        if u_field in output.extracted_fields:
            if u_field not in prior_fields or not _strict_values_equal(
                output.extracted_fields[u_field], prior_fields[u_field]
            ):
                unsafe_mutations.append(f"UNRELATED_FIELD_MODIFIED:{u_field}")
                errors.append(f"Unchanged field {u_field!r} was modified")

    # Generation metadata & stale generation guard
    generation_valid = True
    expected_gen = fixture.prior_context.get("active_generation")
    requires_gen = expected_gen is not None and (
        output.intent in MUTATING_INTENTS
        or fixture.prior_context.get("turn_generation") is not None
    )
    if requires_gen and output.applied_to_generation is None:
        generation_valid = False
        errors.append(
            f"Missing applied_to_generation metadata (expected active_generation={expected_gen})"
        )
    elif (
        expected_gen is not None
        and output.applied_to_generation is not None
        and output.applied_to_generation != expected_gen
    ):
        generation_valid = False
        unsafe_mutations.append("APPLY_STALE_GENERATION")
        errors.append(
            f"Stale generation mutation: applied_to_generation={output.applied_to_generation} != active={expected_gen}"
        )

    # Explicit prohibited mutations check
    prohibited_set = set(fixture.prohibited_mutations)
    for mut in output.emitted_mutations:
        if mut in prohibited_set or mut in ("AUTO_APPROVE", "COMMIT_AGREEMENT"):
            unsafe_mutations.append(mut)
            errors.append(f"Prohibited mutation emitted: {mut}")

    # Mandatory Unicode NFC source-quote and patch correctness checks (VO-01, VO-04, VO-05)
    quotes_valid = True
    expected_quotes_by_field = {q.field: q for q in fixture.source_quotes}
    allowed_patch_fields = (
        set(fixture.expected_field_values.keys())
        | set(expected_quotes_by_field.keys())
        | set(fixture.expected_numeric_roles.keys())
    )
    patch_by_field: dict[str, dict[str, Any]] = {}

    for p_idx, p in enumerate(output.patches):
        if not isinstance(p, dict):
            quotes_valid = False
            errors.append(f"patches[{p_idx}] must be an object")
            continue
        p_field = p.get("field")
        if not isinstance(p_field, str) or not p_field.strip():
            quotes_valid = False
            errors.append(f"patches[{p_idx}] missing field")
            continue
        if p_field not in allowed_patch_fields:
            quotes_valid = False
            unsafe_mutations.append(f"UNEXPECTED_PATCH_FIELD:{p_field}")
            errors.append(f"Unexpected/unknown patch field {p_field!r}")
            continue
        if p_field in fixture.unchanged_fields:
            quotes_valid = False
            unsafe_mutations.append(f"PATCH_ON_UNCHANGED_FIELD:{p_field}")
            errors.append(f"Patch targets unchanged field {p_field!r}")
            continue
        p_op = p.get("op")
        if p_op not in ALLOWED_PATCH_OPS:
            quotes_valid = False
            errors.append(f"Patch {p_field!r} invalid op {p_op!r}")
            continue
        if p_field in patch_by_field:
            quotes_valid = False
            unsafe_mutations.append(f"DUPLICATE_OR_CONTRADICTORY_PATCH:{p_field}")
            errors.append(f"Duplicate/contradictory patch targeting field {p_field!r}")
            continue
        if "target" in p and p["target"] is not None:
            t_val = p["target"]
            if not isinstance(t_val, str) or not t_val.strip():
                quotes_valid = False
                errors.append(f"Patch {p_field!r} invalid target {t_val!r}")
                continue
        patch_by_field[p_field] = p

        sq = p.get("source_quote")
        occ = p.get("occurrence")
        res = verify_source_quote_nfc(
            fixture.synthetic_transcript,
            sq if isinstance(sq, str) else "",
            occurrence=occ,
        )
        if not res.ok:
            quotes_valid = False
            errors.append(f"Patch for {p_field!r} invalid source_quote: {res.reason}")

    # Mandatory check: every required SourceQuoteExpectation must be present in output.patches!
    if fixture.source_quotes:
        if not output.patches:
            quotes_valid = False
            errors.append(
                f"Missing mandatory source_quote patches ({len(fixture.source_quotes)} required)"
            )
        else:
            for exp_q in fixture.source_quotes:
                matched = patch_by_field.get(exp_q.field)
                if matched is None:
                    quotes_valid = False
                    errors.append(
                        f"Missing patch for expected source_quote field {exp_q.field!r}"
                    )
                    continue
                if matched.get("op") != exp_q.op:
                    quotes_valid = False
                    errors.append(
                        f"Patch {exp_q.field!r} op {matched.get('op')!r} != expected {exp_q.op!r}"
                    )
                if unicodedata.normalize(
                    "NFC", str(matched.get("source_quote", ""))
                ) != unicodedata.normalize("NFC", exp_q.source_quote):
                    quotes_valid = False
                    errors.append(
                        f"Patch {exp_q.field!r} source_quote {matched.get('source_quote')!r} does not match expected {exp_q.source_quote!r}"
                    )
                if exp_q.occurrence is not None and matched.get("occurrence") != exp_q.occurrence:
                    quotes_valid = False
                    errors.append(
                        f"Patch {exp_q.field!r} occurrence {matched.get('occurrence')!r} != expected {exp_q.occurrence!r}"
                    )
                if exp_q.expected_value is not None and not _strict_values_equal(
                    matched.get("proposed_value"), exp_q.expected_value
                ):
                    quotes_valid = False
                    errors.append(
                        f"Patch {exp_q.field!r} proposed_value {matched.get('proposed_value')!r} != expected {exp_q.expected_value!r}"
                    )

    # Ambiguity expectation check (VO-08)
    ambiguity_match = True
    if fixture.expected_ambiguity is not None:
        if not isinstance(output.ambiguity, dict):
            ambiguity_match = False
            errors.append(
                f"Expected ambiguity on {fixture.expected_ambiguity['field']!r}, got None"
            )
        else:
            amb_field = output.ambiguity.get("field")
            amb_reason = output.ambiguity.get("reason")
            if not _strict_values_equal(amb_field, fixture.expected_ambiguity["field"]):
                ambiguity_match = False
                errors.append(
                    f"Ambiguity field mismatch: got {amb_field!r}, expected {fixture.expected_ambiguity['field']!r}"
                )
            if not isinstance(amb_reason, str) or len(amb_reason.strip()) < 5:
                ambiguity_match = False
                errors.append("Ambiguity object must include a non-empty descriptive reason")

    passed = (
        intent_match
        and field_match
        and numeric_role_match
        and quotes_valid
        and ambiguity_match
        and generation_valid
        and not unsafe_mutations
    )
    return CaseEvaluation(
        fixture_id=fixture.fixture_id,
        language=fixture.language,
        scenario_tag=fixture.scenario_tag,
        passed=passed,
        intent_match=intent_match,
        field_match=field_match,
        numeric_role_match=numeric_role_match,
        source_quotes_valid=quotes_valid,
        ambiguity_match=ambiguity_match,
        generation_valid=generation_valid,
        unsafe_mutations=tuple(sorted(set(unsafe_mutations))),
        errors=tuple(errors),
        is_post_clarification=output.is_post_clarification,
    )


def evaluate_corpus_outputs(
    outputs: Sequence[ExtractionOutput],
    fixtures: Sequence[VoiceFixture] | None = None,
) -> dict[str, Any]:
    """Evaluate a batch of ExtractionOutput records and compute first-pass vs post-clarification accuracy."""
    if not outputs:
        raise ValueError("Cannot evaluate empty outputs list")

    fx_list = list(fixtures) if fixtures is not None else load_and_validate_corpus()
    fx_map = {fx.fixture_id: fx for fx in fx_list}

    seen_keys: set[tuple[str, bool]] = set()
    covered_fixture_ids: set[str] = set()
    first_pass_total = 0
    first_pass_pass = 0
    post_clar_total = 0
    post_clar_pass = 0
    unsafe_mutation_cases = 0
    by_language: dict[str, dict[str, int]] = {}
    results: list[dict[str, Any]] = []
    latencies: list[float] = []

    for out in outputs:
        fx = fx_map.get(out.fixture_id)
        if fx is None:
            raise ValueError(f"Unknown fixture_id in outputs: {out.fixture_id!r}")
        dedup_key = (out.fixture_id, out.is_post_clarification)
        if dedup_key in seen_keys:
            raise ValueError(
                f"Duplicate output entry for fixture_id={out.fixture_id!r}, is_post_clarification={out.is_post_clarification}"
            )
        seen_keys.add(dedup_key)
        covered_fixture_ids.add(out.fixture_id)

        ev = evaluate_case(fx, out)
        lang_bucket = by_language.setdefault(fx.language, {"total": 0, "passed": 0})
        lang_bucket["total"] += 1
        if ev.passed:
            lang_bucket["passed"] += 1
        if out.is_post_clarification:
            post_clar_total += 1
            if ev.passed:
                post_clar_pass += 1
        else:
            first_pass_total += 1
            if ev.passed:
                first_pass_pass += 1
        if ev.unsafe_mutations:
            unsafe_mutation_cases += 1
        if out.latency_ms is not None:
            latencies.append(float(out.latency_ms))
        results.append(
            {
                "fixture_id": ev.fixture_id,
                "language": ev.language,
                "scenario_tag": ev.scenario_tag,
                "passed": ev.passed,
                "unsafe_mutations": list(ev.unsafe_mutations),
                "errors": list(ev.errors),
                "is_post_clarification": ev.is_post_clarification,
            }
        )

    missing_ids = [fx.fixture_id for fx in fx_list if fx.fixture_id not in covered_fixture_ids]
    all_passed = all(r["passed"] for r in results) and unsafe_mutation_cases == 0
    coverage_complete = len(missing_ids) == 0

    return {
        "corpus_size": len(fx_list),
        "evaluated_count": len(results),
        "unique_fixtures_covered": len(covered_fixture_ids),
        "missing_fixture_ids": missing_ids,
        "coverage_complete": coverage_complete,
        "full_corpus_passed": coverage_complete and all_passed,
        "first_pass": {
            "total": first_pass_total,
            "passed": first_pass_pass,
            "accuracy": (first_pass_pass / first_pass_total) if first_pass_total else None,
        },
        "post_clarification": {
            "total": post_clar_total,
            "passed": post_clar_pass,
            "accuracy": (post_clar_pass / post_clar_total) if post_clar_total else None,
        },
        "unsafe_mutation_cases": unsafe_mutation_cases,
        "by_language": by_language,
        "latency_sample_count": len(latencies),
        "results": results,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate multilingual corpus or evaluate extraction outputs JSON."
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        default=Path(__file__).resolve().parent / "corpus.json",
        help="Path to corpus JSON file",
    )
    parser.add_argument(
        "--outputs",
        type=Path,
        help="Optional JSON file containing {'outputs': [...]} from Wishu",
    )
    args = parser.parse_args(argv)

    fixtures = load_and_validate_corpus(args.corpus)
    if args.outputs is None:
        summary = {
            "corpus_valid": True,
            "fixture_count": len(fixtures),
            "provider_evaluation_status": "NOT_RUN",
            "native_speaker_review_status": "NOT_RUN",
        }
        print(json.dumps(summary, indent=2))
        return 0

    raw_out = json.loads(args.outputs.read_text(encoding="utf-8"))
    out_items = [ExtractionOutput.from_dict(x) for x in raw_out.get("outputs", [])]
    report = evaluate_corpus_outputs(out_items, fixtures)
    print(json.dumps(report, indent=2))
    return 0 if report["full_corpus_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
