"""Module 2 — Multilingual Extraction Verification Toolkit (G02, C09, B16, C15)."""

from verification.voice.evaluator import (
    CaseEvaluation,
    ExtractionOutput,
    assert_r2_compound_ungrounded_preview_contract,
    evaluate_case,
    evaluate_corpus_outputs,
    verify_source_quote_nfc,
    verify_source_quote_r2,
)
from verification.voice.schema import (
    ALLOWED_INTENTS,
    ALLOWED_ROLES,
    CorpusValidationError,
    VoiceFixture,
    load_and_validate_corpus,
    validate_corpus_data,
)

__all__ = [
    "ALLOWED_INTENTS",
    "ALLOWED_ROLES",
    "CaseEvaluation",
    "CorpusValidationError",
    "ExtractionOutput",
    "VoiceFixture",
    "assert_r2_compound_ungrounded_preview_contract",
    "evaluate_case",
    "evaluate_corpus_outputs",
    "load_and_validate_corpus",
    "validate_corpus_data",
    "verify_source_quote_nfc",
    "verify_source_quote_r2",
]
