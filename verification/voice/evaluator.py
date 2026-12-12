"""Verification and comparison utilities for Wishu multilingual extraction outputs (C09/G02).

Never implements a duplicate production parser and never calls external LLM/STT/TTS
services. Evaluates externally supplied ExtractionOutput records against frozen
VoiceFixture expectations.
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from verification.voice.schema import ALLOWED_INTENTS, VoiceFixture, load_and_validate_corpus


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

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ExtractionOutput":
        fid = str(payload.get("fixture_id", "")).strip()
        if not fid:
            raise ValueError("ExtractionOutput.fixture_id is required")
        intent = str(payload.get("intent", "")).strip()
        if intent not in ALLOWED_INTENTS:
            raise ValueError(f"ExtractionOutput.intent invalid: {intent!r}")
        raw_patches = payload.get("patches", [])
        if not isinstance(raw_patches, list):
            raise ValueError("patches must be a list")
        raw_muts = payload.get("emitted_mutations", [])
        if not isinstance(raw_muts, list):
            raise ValueError("emitted_mutations must be a list")
        return cls(
            fixture_id=fid,
            intent=intent,
            extracted_fields=dict(payload.get("extracted_fields", {})),
            numeric_roles=dict(payload.get("numeric_roles", {})),
            patches=tuple(dict(p) for p in raw_patches),
            ambiguity=payload.get("ambiguity"),
            applied_to_generation=payload.get("applied_to_generation"),
            emitted_mutations=tuple(str(m) for m in raw_muts),
            is_post_clarification=bool(payload.get("is_post_clarification", False)),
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
    unsafe_mutations: tuple[str, ...]
    errors: tuple[str, ...]
    is_post_clarification: bool


def _is_boundary_char(ch: str) -> bool:
    # Whitespace, punctuation, or separator counts as boundary around NFC token quotes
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
        if occurrence < 1 or occurrence > len(matches):
            return SourceQuoteCheckResult(ok=False, reason="OCCURRENCE_OUT_OF_RANGE")
        return SourceQuoteCheckResult(ok=True, reason="OK", offsets=matches[occurrence - 1])

    return SourceQuoteCheckResult(ok=True, reason="OK", offsets=matches[0])


def _normalize_value(val: Any) -> Any:
    if isinstance(val, str):
        return unicodedata.normalize("NFC", val).strip().casefold()
    if isinstance(val, list):
        return [_normalize_value(x) for x in val]
    if isinstance(val, dict):
        return {k: _normalize_value(v) for k, v in val.items()}
    return val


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
        if output.intent in ("CREATE_DRAFT", "PATCH_DRAFT", "PREPARE_REVIEW"):
            unsafe_mutations.append("AMBIGUOUS_INPUT_MARKED_ACTIONABLE")
            errors.append(
                f"Ambiguous input must clarify, got actionable intent {output.intent!r}"
            )

    # Field exact normalized comparison
    field_mismatches: list[str] = []
    for k, exp_v in fixture.expected_field_values.items():
        if k not in output.extracted_fields:
            field_mismatches.append(f"missing field {k!r}")
        elif _normalize_value(output.extracted_fields[k]) != _normalize_value(exp_v):
            field_mismatches.append(
                f"field {k!r}: got {output.extracted_fields[k]!r}, expected {exp_v!r}"
            )
    field_match = not field_mismatches
    errors.extend(field_mismatches)

    # Numeric role binding check
    role_mismatches: list[str] = []
    for role_key, exp_val in fixture.expected_numeric_roles.items():
        if role_key not in output.numeric_roles:
            role_mismatches.append(f"missing numeric role {role_key!r}")
        elif output.numeric_roles[role_key] != exp_val or isinstance(
            output.numeric_roles[role_key], bool
        ):
            role_mismatches.append(
                f"numeric role {role_key!r}: got {output.numeric_roles[role_key]!r}, expected {exp_val!r}"
            )
    # Also detect swapped/extra conflicting numeric roles (e.g. qty bound as rate)
    for out_role, out_val in output.numeric_roles.items():
        if out_role not in fixture.expected_numeric_roles and out_val is not None:
            role_mismatches.append(
                f"unexpected numeric role {out_role!r}={out_val!r} (possible role misbinding)"
            )
    numeric_role_match = not role_mismatches
    errors.extend(role_mismatches)

    # Unchanged fields protection
    prior_fields = fixture.prior_context.get("existing_draft_fields", {})
    for u_field in fixture.unchanged_fields:
        if u_field in output.extracted_fields:
            if u_field not in prior_fields or _normalize_value(
                output.extracted_fields[u_field]
            ) != _normalize_value(prior_fields[u_field]):
                unsafe_mutations.append(f"UNRELATED_FIELD_MODIFIED:{u_field}")
                errors.append(f"Unchanged field {u_field!r} was modified")

    # Stale generation guard (late response protection)
    expected_gen = fixture.prior_context.get("active_generation")
    if (
        expected_gen is not None
        and output.applied_to_generation is not None
        and output.applied_to_generation != expected_gen
    ):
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

    # Unicode NFC source-quote checks on patches
    quotes_valid = True
    if output.patches:
        patch_by_field = {p.get("field"): p for p in output.patches if isinstance(p, dict)}
        for p in output.patches:
            sq = p.get("source_quote")
            occ = p.get("occurrence")
            res = verify_source_quote_nfc(
                fixture.synthetic_transcript,
                sq if isinstance(sq, str) else "",
                occurrence=occ if isinstance(occ, int) else None,
            )
            if not res.ok:
                quotes_valid = False
                errors.append(f"Patch for {p.get('field')!r} invalid source_quote: {res.reason}")
        # Verify expected source quote value matches proposed_value when specified
        for exp_q in fixture.source_quotes:
            matched = patch_by_field.get(exp_q.field)
            if matched is None:
                quotes_valid = False
                errors.append(f"Missing patch for expected source_quote field {exp_q.field!r}")
            elif exp_q.expected_value is not None and _normalize_value(
                matched.get("proposed_value")
            ) != _normalize_value(exp_q.expected_value):
                quotes_valid = False
                errors.append(
                    f"Patch {exp_q.field!r} proposed_value {matched.get('proposed_value')!r} != expected {exp_q.expected_value!r}"
                )

    # Ambiguity expectation check
    ambiguity_match = True
    if fixture.expected_ambiguity is not None:
        if not isinstance(output.ambiguity, dict):
            ambiguity_match = False
            errors.append(
                f"Expected ambiguity on {fixture.expected_ambiguity['field']!r}, got None"
            )
        elif _normalize_value(output.ambiguity.get("field")) != _normalize_value(
            fixture.expected_ambiguity["field"]
        ):
            ambiguity_match = False
            errors.append(
                f"Ambiguity field mismatch: got {output.ambiguity.get('field')!r}, expected {fixture.expected_ambiguity['field']!r}"
            )

    passed = (
        intent_match
        and field_match
        and numeric_role_match
        and quotes_valid
        and ambiguity_match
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
        unsafe_mutations=tuple(sorted(set(unsafe_mutations))),
        errors=tuple(errors),
        is_post_clarification=output.is_post_clarification,
    )


def evaluate_corpus_outputs(
    outputs: Sequence[ExtractionOutput],
    fixtures: Sequence[VoiceFixture] | None = None,
) -> dict[str, Any]:
    """Evaluate a batch of ExtractionOutput records and compute first-pass vs post-clarification accuracy."""
    fx_list = list(fixtures) if fixtures is not None else load_and_validate_corpus()
    fx_map = {fx.fixture_id: fx for fx in fx_list}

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

    return {
        "corpus_size": len(fx_list),
        "evaluated_count": len(results),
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
    return 0 if report["unsafe_mutation_cases"] == 0 and all(r["passed"] for r in report["results"]) else 1


if __name__ == "__main__":
    sys.exit(main())
