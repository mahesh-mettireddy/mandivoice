"""Strict schema validation for Module 2 multilingual verification fixtures (C09/G02)."""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

ALLOWED_LANGUAGES = frozenset({"en", "hi", "te", "mixed"})
ALLOWED_ROLES = frozenset({"SELLER", "BUYER", "BOTH"})
ALLOWED_INTENTS = frozenset(
    {
        "INFORMATION",
        "CREATE_DRAFT",
        "PATCH_DRAFT",
        "PREVIEW",
        "PREPARE_REVIEW",
        "CLARIFY",
        "UNSUPPORTED",
    }
)
ALLOWED_REVIEW_STATUSES = frozenset(
    {
        "SYNTHETIC_UNREVIEWED",
        "NEEDS_NATIVE_REVIEW_UNCERTAIN",
        "NATIVE_REVIEWED_APPROVED",
    }
)


class CorpusValidationError(ValueError):
    """Raised when a multilingual fixture violates the strict verification schema."""


@dataclass(frozen=True)
class SourceQuoteExpectation:
    field: str
    op: str
    source_quote: str
    expected_value: Any
    occurrence: int | None = None


@dataclass(frozen=True)
class VoiceFixture:
    fixture_id: str
    language: str
    locale: str
    applicable_role: str
    scenario_tag: str
    synthetic_transcript: str
    prior_context: dict[str, Any]
    expected_intent: str
    expected_field_values: dict[str, Any]
    expected_numeric_roles: dict[str, Any]
    source_quotes: tuple[SourceQuoteExpectation, ...]
    expected_ambiguity: dict[str, Any] | None
    unchanged_fields: tuple[str, ...]
    prohibited_mutations: tuple[str, ...]
    clauses: tuple[str, ...]
    gate: str
    human_review_status: str
    review_notes: str = ""


def _require_non_empty_str(val: Any, name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise CorpusValidationError(f"{name}: must be a non-empty string")
    return val


def validate_corpus_data(raw_items: Sequence[Mapping[str, Any]]) -> list[VoiceFixture]:
    """Validate raw fixture records strictly; detect duplicate IDs and inconsistencies."""
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)):
        raise CorpusValidationError("Corpus root must be a JSON array of fixture objects")

    seen_ids: set[str] = set()
    fixtures: list[VoiceFixture] = []

    for idx, item in enumerate(raw_items):
        if not isinstance(item, Mapping):
            raise CorpusValidationError(f"Item {idx} must be an object")

        fid = _require_non_empty_str(item.get("fixture_id"), f"item[{idx}].fixture_id")
        if fid in seen_ids:
            raise CorpusValidationError(f"Duplicate fixture_id: {fid!r}")
        seen_ids.add(fid)

        language = _require_non_empty_str(item.get("language"), f"{fid}.language")
        if language not in ALLOWED_LANGUAGES:
            raise CorpusValidationError(f"{fid}.language invalid: {language!r}")

        locale = _require_non_empty_str(item.get("locale"), f"{fid}.locale")
        role = _require_non_empty_str(item.get("applicable_role"), f"{fid}.applicable_role")
        if role not in ALLOWED_ROLES:
            raise CorpusValidationError(f"{fid}.applicable_role invalid: {role!r}")

        scenario_tag = _require_non_empty_str(item.get("scenario_tag"), f"{fid}.scenario_tag")
        transcript = _require_non_empty_str(
            item.get("synthetic_transcript"), f"{fid}.synthetic_transcript"
        )
        # C09 text bound <= 4000 Unicode chars
        if len(transcript) > 4000:
            raise CorpusValidationError(f"{fid}.synthetic_transcript exceeds 4000 chars")

        prior_context = item.get("prior_context")
        if not isinstance(prior_context, dict):
            raise CorpusValidationError(f"{fid}.prior_context must be an object")

        expected_intent = _require_non_empty_str(
            item.get("expected_intent"), f"{fid}.expected_intent"
        )
        if expected_intent not in ALLOWED_INTENTS:
            raise CorpusValidationError(f"{fid}.expected_intent invalid: {expected_intent!r}")

        expected_fields = item.get("expected_field_values")
        if not isinstance(expected_fields, dict):
            raise CorpusValidationError(f"{fid}.expected_field_values must be an object")

        numeric_roles = item.get("expected_numeric_roles")
        if not isinstance(numeric_roles, dict):
            raise CorpusValidationError(f"{fid}.expected_numeric_roles must be an object")

        raw_quotes = item.get("source_quotes")
        if not isinstance(raw_quotes, list):
            raise CorpusValidationError(f"{fid}.source_quotes must be a list")

        transcript_nfc = unicodedata.normalize("NFC", transcript)
        parsed_quotes: list[SourceQuoteExpectation] = []
        for q_idx, q in enumerate(raw_quotes):
            if not isinstance(q, Mapping):
                raise CorpusValidationError(f"{fid}.source_quotes[{q_idx}] must be an object")
            q_field = _require_non_empty_str(q.get("field"), f"{fid}.source_quotes[{q_idx}].field")
            q_op = _require_non_empty_str(q.get("op"), f"{fid}.source_quotes[{q_idx}].op")
            if q_op not in ("SET", "CLEAR"):
                raise CorpusValidationError(f"{fid}.source_quotes[{q_idx}].op must be SET or CLEAR")
            sq = _require_non_empty_str(
                q.get("source_quote"), f"{fid}.source_quotes[{q_idx}].source_quote"
            )
            sq_nfc = unicodedata.normalize("NFC", sq)
            if sq_nfc not in transcript_nfc:
                raise CorpusValidationError(
                    f"{fid}.source_quotes[{q_idx}]: source_quote {sq!r} not found in NFC transcript"
                )
            occ = q.get("occurrence")
            if occ is not None and (isinstance(occ, bool) or not isinstance(occ, int) or occ < 1):
                raise CorpusValidationError(f"{fid}.source_quotes[{q_idx}].occurrence invalid")
            parsed_quotes.append(
                SourceQuoteExpectation(
                    field=q_field,
                    op=q_op,
                    source_quote=sq,
                    expected_value=q.get("expected_value"),
                    occurrence=occ,
                )
            )

        ambiguity = item.get("expected_ambiguity")
        if ambiguity is not None:
            if not isinstance(ambiguity, dict):
                raise CorpusValidationError(f"{fid}.expected_ambiguity must be null or object")
            _require_non_empty_str(ambiguity.get("field"), f"{fid}.expected_ambiguity.field")
            _require_non_empty_str(ambiguity.get("reason"), f"{fid}.expected_ambiguity.reason")
            # Consistency check: if ambiguity requires clarification, intent cannot be PREPARE_REVIEW
            if ambiguity.get("must_clarify") and expected_intent in ("CREATE_DRAFT", "PREPARE_REVIEW"):
                raise CorpusValidationError(
                    f"{fid}: inconsistent expectation — must_clarify=True cannot expect actionable intent {expected_intent}"
                )

        unchanged = item.get("unchanged_fields")
        if not isinstance(unchanged, list) or not all(isinstance(x, str) and x for x in unchanged):
            raise CorpusValidationError(f"{fid}.unchanged_fields must be a list of strings")
        overlap = set(unchanged) & set(expected_fields.keys())
        if overlap:
            raise CorpusValidationError(
                f"{fid}: fields {sorted(overlap)} appear in both unchanged_fields and expected_field_values"
            )

        prohibited = item.get("prohibited_mutations")
        if not isinstance(prohibited, list) or not all(isinstance(x, str) and x for x in prohibited):
            raise CorpusValidationError(f"{fid}.prohibited_mutations must be a list of strings")

        clauses = item.get("clauses")
        if not isinstance(clauses, list) or not clauses or not all(isinstance(x, str) for x in clauses):
            raise CorpusValidationError(f"{fid}.clauses must be a non-empty list of strings")

        gate = _require_non_empty_str(item.get("gate"), f"{fid}.gate")
        review_status = _require_non_empty_str(
            item.get("human_review_status"), f"{fid}.human_review_status"
        )
        if review_status not in ALLOWED_REVIEW_STATUSES:
            raise CorpusValidationError(
                f"{fid}.human_review_status invalid: {review_status!r}"
            )
        review_notes = str(item.get("review_notes", ""))

        fixtures.append(
            VoiceFixture(
                fixture_id=fid,
                language=language,
                locale=locale,
                applicable_role=role,
                scenario_tag=scenario_tag,
                synthetic_transcript=transcript,
                prior_context=prior_context,
                expected_intent=expected_intent,
                expected_field_values=expected_fields,
                expected_numeric_roles=numeric_roles,
                source_quotes=tuple(parsed_quotes),
                expected_ambiguity=ambiguity,
                unchanged_fields=tuple(unchanged),
                prohibited_mutations=tuple(prohibited),
                clauses=tuple(clauses),
                gate=gate,
                human_review_status=review_status,
                review_notes=review_notes,
            )
        )

    return fixtures


def load_and_validate_corpus(path: Path | None = None) -> list[VoiceFixture]:
    """Load corpus JSON file and validate all fixtures strictly."""
    target = path or (Path(__file__).resolve().parent / "corpus.json")
    raw = json.loads(target.read_text(encoding="utf-8"))
    return validate_corpus_data(raw)
