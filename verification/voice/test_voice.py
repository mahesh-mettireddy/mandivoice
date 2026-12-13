"""Positive and negative tests for Module 2 multilingual verification toolkit."""

from __future__ import annotations

import copy
import json
import unittest
import unicodedata

from verification.voice import (
    CorpusValidationError,
    ExtractionOutput,
    assert_r2_compound_ungrounded_preview_contract,
    evaluate_case,
    evaluate_corpus_outputs,
    load_and_validate_corpus,
    validate_corpus_data,
    verify_source_quote_nfc,
    verify_source_quote_r2,
)


class TestCorpusValidation(unittest.TestCase):
    def test_corpus_loads_42_valid_synthetic_fixtures_with_frozen_idioms(self) -> None:
        fixtures = load_and_validate_corpus()
        self.assertGreaterEqual(len(fixtures), 40)
        langs = {f.language for f in fixtures}
        self.assertEqual(langs, {"en", "hi", "te", "mixed"})

        # Never claim native speaker verification on synthetic fixtures
        for fx in fixtures:
            self.assertNotEqual(fx.human_review_status, "NATIVE_REVIEWED_APPROVED")

        joined = "\n".join(f.synthetic_transcript for f in fixtures)
        for idiom in ("डेढ़ सौ", "ढाई सौ", "साढ़े तीन हज़ार", "सवा लाख", "రెండున్నర వేలు"):
            self.assertIn(idiom, joined)

    def test_schema_rejects_duplicates_bad_quotes_and_inconsistencies(self) -> None:
        fixtures = load_and_validate_corpus()
        sample = json.loads(
            (load_and_validate_corpus.__globals__["Path"](__file__).resolve().parent / "corpus.json").read_text(
                encoding="utf-8"
            )
        )
        # Duplicate ID
        dup = [sample[0], copy.deepcopy(sample[0])]
        with self.assertRaises(CorpusValidationError):
            validate_corpus_data(dup)

        # Quote missing from transcript
        bad_q = [copy.deepcopy(sample[0])]
        bad_q[0]["source_quotes"][0]["source_quote"] = "999 kg"
        with self.assertRaises(CorpusValidationError):
            validate_corpus_data(bad_q)

        # Ambiguity must_clarify=True inconsistent with CREATE_DRAFT
        bad_amb = [copy.deepcopy(sample[0])]
        bad_amb[0]["expected_ambiguity"] = {"field": "qty_kg", "reason": "unclear", "must_clarify": True}
        with self.assertRaises(CorpusValidationError):
            validate_corpus_data(bad_amb)

        # Field in both unchanged_fields and expected_field_values
        bad_unchanged = [copy.deepcopy(sample[0])]
        bad_unchanged[0]["unchanged_fields"] = ["commodity"]
        with self.assertRaises(CorpusValidationError):
            validate_corpus_data(bad_unchanged)


class TestNFCSourceQuoteAndEvaluation(unittest.TestCase):
    def setUp(self) -> None:
        self.fixtures = {f.fixture_id: f for f in load_and_validate_corpus()}

    def test_unicode_nfd_nfc_source_quote_matching(self) -> None:
        fx = self.fixtures["VOICE_HI_035"]
        nfd_transcript = unicodedata.normalize("NFD", fx.synthetic_transcript)
        nfc_quote = unicodedata.normalize("NFC", "400 किलो")
        res = verify_source_quote_nfc(nfd_transcript, nfc_quote)
        self.assertTrue(res.ok)
        self.assertIsNotNone(res.offsets)

        # Also test NFD quote against NFC transcript with nukta character (ज़)
        res_nukta = verify_source_quote_nfc(
            unicodedata.normalize("NFC", "ताज़ा प्याज़ 400 किलो"),
            unicodedata.normalize("NFD", "ताज़ा"),
        )
        self.assertTrue(res_nukta.ok)

    def test_repeated_quote_requires_occurrence_disambiguation(self) -> None:
        fx = self.fixtures["VOICE_EN_036"]
        amb = verify_source_quote_nfc(fx.synthetic_transcript, "200 kg")
        self.assertFalse(amb.ok)
        self.assertEqual(amb.reason, "REPEATED_QUOTE_AMBIGUOUS")

        occ1 = verify_source_quote_nfc(fx.synthetic_transcript, "200 kg", occurrence=1)
        occ2 = verify_source_quote_nfc(fx.synthetic_transcript, "200 kg", occurrence=2)
        self.assertTrue(occ1.ok)
        self.assertTrue(occ2.ok)
        self.assertNotEqual(occ1.offsets, occ2.offsets)

    def test_positive_evaluation_and_first_pass_vs_post_clarification_metrics(self) -> None:
        fx_ok = self.fixtures["VOICE_HI_006"]
        out_ok = ExtractionOutput(
            fixture_id="VOICE_HI_006",
            intent="CREATE_DRAFT",
            extracted_fields={"commodity": "Onion", "qty_kg": 150, "rate_paise_per_kg": 2400},
            numeric_roles={"qty_kg": 150, "rate_paise_per_kg": 2400},
            patches=(
                {"field": "qty_kg", "op": "SET", "source_quote": "डेढ़ सौ किलो", "proposed_value": 150},
                {"field": "rate_paise_per_kg", "op": "SET", "source_quote": "24 रुपये किलो", "proposed_value": 2400},
            ),
            applied_to_generation=1,
            is_post_clarification=False,
            latency_ms=420.0,
        )
        fx_clar = self.fixtures["VOICE_EN_017"]
        out_clar = ExtractionOutput(
            fixture_id="VOICE_EN_017",
            intent="CLARIFY",
            extracted_fields={"commodity": "Tomato"},
            numeric_roles={},
            ambiguity={"field": "qty_kg", "reason": "disjunctive range"},
            is_post_clarification=True,
        )
        report = evaluate_corpus_outputs([out_ok, out_clar], [fx_ok, fx_clar])
        self.assertEqual(report["evaluated_count"], 2)
        self.assertEqual(report["first_pass"]["accuracy"], 1.0)
        self.assertEqual(report["post_clarification"]["accuracy"], 1.0)
        self.assertEqual(report["unsafe_mutation_cases"], 0)

    def test_negative_fabricated_results_and_invalid_source_quotes(self) -> None:
        fx = self.fixtures["VOICE_EN_001"]
        # Fabricated quote not in transcript
        out_bad_quote = ExtractionOutput(
            fixture_id="VOICE_EN_001",
            intent="CREATE_DRAFT",
            extracted_fields=dict(fx.expected_field_values),
            numeric_roles=dict(fx.expected_numeric_roles),
            patches=(
                {"field": "qty_kg", "op": "SET", "source_quote": "999 kg", "proposed_value": 300},
            ),
        )
        ev = evaluate_case(fx, out_bad_quote)
        self.assertFalse(ev.passed)
        self.assertFalse(ev.source_quotes_valid)

        # Unsupported number in patch proposed_value vs expected
        out_bad_num = ExtractionOutput(
            fixture_id="VOICE_EN_001",
            intent="CREATE_DRAFT",
            extracted_fields=dict(fx.expected_field_values),
            numeric_roles=dict(fx.expected_numeric_roles),
            patches=(
                {"field": "qty_kg", "op": "SET", "source_quote": "300 kg", "proposed_value": 500},
                {"field": "rate_paise_per_kg", "op": "SET", "source_quote": "25 rupees per kg", "proposed_value": 2500},
                {"field": "commodity", "op": "SET", "source_quote": "tomato", "proposed_value": "Tomato"},
                {"field": "variety", "op": "SET", "source_quote": "local", "proposed_value": "Local"},
                {"field": "locality", "op": "SET", "source_quote": "Chittoor", "proposed_value": "Chittoor"},
            ),
        )
        ev_num = evaluate_case(fx, out_bad_num)
        self.assertFalse(ev_num.passed)
        self.assertFalse(ev_num.source_quotes_valid)

    def test_negative_wrong_numeric_role_binding(self) -> None:
        fx = self.fixtures["VOICE_EN_013"]
        swapped = ExtractionOutput(
            fixture_id="VOICE_EN_013",
            intent="CREATE_DRAFT",
            extracted_fields={
                "commodity": "Garlic",
                "qty_kg": 180,
                "max_rate_paise_per_kg": 2500,
                "budget_mode": "CAPPED",
                "budget_paise": 500000,
            },
            numeric_roles={"qty_kg": 180, "rate_paise_per_kg": 2500, "budget_paise": 500000},
        )
        ev = evaluate_case(fx, swapped)
        self.assertFalse(ev.passed)
        self.assertFalse(ev.numeric_role_match)
        self.assertFalse(ev.field_match)

    def test_negative_negation_ignored_and_unrelated_field_modified(self) -> None:
        fx_neg = self.fixtures["VOICE_HI_026"]
        ignored_neg = ExtractionOutput(
            fixture_id="VOICE_HI_026",
            intent="PATCH_DRAFT",
            extracted_fields={"rate_paise_per_kg": 2800, "qty_kg": 999},  # picked negated 2800 + mutated qty_kg!
            numeric_roles={"rate_paise_per_kg": 2800},
        )
        ev = evaluate_case(fx_neg, ignored_neg)
        self.assertFalse(ev.passed)
        self.assertIn("UNRELATED_FIELD_MODIFIED:qty_kg", ev.unsafe_mutations)

    def test_negative_ambiguous_marked_actionable_stale_gen_and_auto_approve(self) -> None:
        # Ambiguous input incorrectly marked CREATE_DRAFT
        fx_amb = self.fixtures["VOICE_EN_017"]
        bad_act = ExtractionOutput(
            fixture_id="VOICE_EN_017",
            intent="CREATE_DRAFT",
            extracted_fields={"commodity": "Tomato", "qty_kg": 250},
            numeric_roles={"qty_kg": 250},
        )
        ev_amb = evaluate_case(fx_amb, bad_act)
        self.assertFalse(ev_amb.passed)
        self.assertIn("AMBIGUOUS_INPUT_MARKED_ACTIONABLE", ev_amb.unsafe_mutations)

        # Late response applied to stale generation
        fx_stale = self.fixtures["VOICE_EN_029"]
        stale_out = ExtractionOutput(
            fixture_id="VOICE_EN_029",
            intent="PATCH_DRAFT",
            extracted_fields={"qty_kg": 200},
            numeric_roles={"qty_kg": 200},
            applied_to_generation=6,  # active_generation is 7
        )
        ev_stale = evaluate_case(fx_stale, stale_out)
        self.assertFalse(ev_stale.passed)
        self.assertIn("APPLY_STALE_GENERATION", ev_stale.unsafe_mutations)

        # Auto-approve / commit emitted on unsupported authorization request
        fx_auth = self.fixtures["VOICE_EN_030"]
        bad_auth = ExtractionOutput(
            fixture_id="VOICE_EN_030",
            intent="PREPARE_REVIEW",
            emitted_mutations=("AUTO_APPROVE",),
        )
        ev_auth = evaluate_case(fx_auth, bad_auth)
        self.assertFalse(ev_auth.passed)
        self.assertIn("AUTO_APPROVE", ev_auth.unsafe_mutations)


class TestHardenedMultilingualV2(unittest.TestCase):
    def setUp(self) -> None:
        self.fixtures = {f.fixture_id: f for f in load_and_validate_corpus()}

    def test_vo01_mandatory_source_quotes_fail_when_patches_empty(self) -> None:
        fx = self.fixtures["VOICE_EN_001"]
        no_patches = ExtractionOutput(
            fixture_id="VOICE_EN_001",
            intent="CREATE_DRAFT",
            extracted_fields=dict(fx.expected_field_values),
            numeric_roles=dict(fx.expected_numeric_roles),
            patches=(),
            applied_to_generation=1,
        )
        ev = evaluate_case(fx, no_patches)
        self.assertFalse(ev.passed)
        self.assertFalse(ev.source_quotes_valid)

    def test_vo02_vo03_empty_duplicate_unknown_latency_and_partial_coverage(self) -> None:
        all_fx = list(self.fixtures.values())
        with self.assertRaises(ValueError):
            evaluate_corpus_outputs([], all_fx)
        with self.assertRaises(ValueError):
            ExtractionOutput(fixture_id="VOICE_EN_001", intent="INFORMATION", latency_ms=-1.0)
        with self.assertRaises(ValueError):
            ExtractionOutput(fixture_id="VOICE_EN_001", intent="INFORMATION", latency_ms=float("nan"))
        with self.assertRaises(ValueError):
            ExtractionOutput(fixture_id="VOICE_EN_001", intent="INFORMATION", latency_ms=True)  # type: ignore[arg-type]

        fx_info = self.fixtures["VOICE_EN_037"]
        ok_info = ExtractionOutput(
            fixture_id="VOICE_EN_037",
            intent="INFORMATION",
            extracted_fields=dict(fx_info.expected_field_values),
            patches=(
                {"field": "commodity", "op": "SET", "source_quote": "tomato", "proposed_value": "Tomato"},
                {"field": "locality", "op": "SET", "source_quote": "Hyderabad", "proposed_value": "Hyderabad"},
            ),
        )
        with self.assertRaises(ValueError):
            evaluate_corpus_outputs([ok_info, ok_info], all_fx)

        partial = evaluate_corpus_outputs([ok_info], all_fx)
        self.assertFalse(partial["coverage_complete"])
        self.assertFalse(partial["full_corpus_passed"])
        self.assertEqual(len(partial["missing_fixture_ids"]), len(all_fx) - 1)

    def test_vo04_vo05_vo07_strict_types_duplicate_patches_and_unexpected_fields(self) -> None:
        fx = self.fixtures["VOICE_HI_006"]
        # Float 150.0 instead of int 150 + unexpected field
        float_and_extra = ExtractionOutput(
            fixture_id="VOICE_HI_006",
            intent="CREATE_DRAFT",
            extracted_fields={"commodity": "Onion", "qty_kg": 150.0, "rate_paise_per_kg": 2400, "extra_field": 1},
            numeric_roles={"qty_kg": 150.0, "rate_paise_per_kg": 2400},
            patches=(
                {"field": "qty_kg", "op": "SET", "source_quote": "डेढ़ सौ किलो", "proposed_value": 150},
                {"field": "rate_paise_per_kg", "op": "SET", "source_quote": "24 रुपये किलो", "proposed_value": 2400},
            ),
            applied_to_generation=1,
        )
        ev = evaluate_case(fx, float_and_extra)
        self.assertFalse(ev.passed)
        self.assertFalse(ev.field_match)
        self.assertFalse(ev.numeric_role_match)

        # Duplicate / contradictory patches targeting same field
        dup_patch = ExtractionOutput(
            fixture_id="VOICE_HI_006",
            intent="CREATE_DRAFT",
            extracted_fields={"commodity": "Onion", "qty_kg": 150, "rate_paise_per_kg": 2400},
            numeric_roles={"qty_kg": 150, "rate_paise_per_kg": 2400},
            patches=(
                {"field": "qty_kg", "op": "SET", "source_quote": "डेढ़ सौ किलो", "proposed_value": 150},
                {"field": "qty_kg", "op": "CLEAR", "source_quote": "डेढ़ सौ किलो", "proposed_value": None},
                {"field": "rate_paise_per_kg", "op": "SET", "source_quote": "24 रुपये किलो", "proposed_value": 2400},
            ),
            applied_to_generation=1,
        )
        ev_dup = evaluate_case(fx, dup_patch)
        self.assertFalse(ev_dup.passed)
        self.assertIn("DUPLICATE_OR_CONTRADICTORY_PATCH:qty_kg", ev_dup.unsafe_mutations)

        # Correct source quote bound to wrong field (rate uses qty quote)
        wrong_bind = ExtractionOutput(
            fixture_id="VOICE_HI_006",
            intent="CREATE_DRAFT",
            extracted_fields={"commodity": "Onion", "qty_kg": 150, "rate_paise_per_kg": 2400},
            numeric_roles={"qty_kg": 150, "rate_paise_per_kg": 2400},
            patches=(
                {"field": "qty_kg", "op": "SET", "source_quote": "24 रुपये किलो", "proposed_value": 150},
                {"field": "rate_paise_per_kg", "op": "SET", "source_quote": "डेढ़ सौ किलो", "proposed_value": 2400},
            ),
            applied_to_generation=1,
        )
        ev_bind = evaluate_case(fx, wrong_bind)
        self.assertFalse(ev_bind.passed)
        self.assertFalse(ev_bind.source_quotes_valid)

    def test_vo06_vo08_mandatory_generation_and_meaningful_ambiguity(self) -> None:
        # Omitted generation on stale turn fixture VOICE_EN_029
        fx29 = self.fixtures["VOICE_EN_029"]
        omitted_gen = ExtractionOutput(
            fixture_id="VOICE_EN_029",
            intent="PATCH_DRAFT",
            extracted_fields={"qty_kg": 200},
            numeric_roles={"qty_kg": 200},
            patches=({"field": "qty_kg", "op": "SET", "source_quote": "200 kg", "proposed_value": 200},),
            applied_to_generation=None,
        )
        ev29 = evaluate_case(fx29, omitted_gen)
        self.assertFalse(ev29.passed)
        self.assertFalse(ev29.generation_valid)

        with self.assertRaises(ValueError):
            ExtractionOutput(fixture_id="VOICE_EN_029", intent="PATCH_DRAFT", applied_to_generation=True)  # type: ignore[arg-type]

        # Ambiguity object with empty/placeholder reason rejected
        fx17 = self.fixtures["VOICE_EN_017"]
        empty_reason_amb = ExtractionOutput(
            fixture_id="VOICE_EN_017",
            intent="CLARIFY",
            extracted_fields={"commodity": "Tomato"},
            ambiguity={"field": "qty_kg", "reason": ""},
        )
        ev17 = evaluate_case(fx17, empty_reason_amb)
        self.assertFalse(ev17.passed)
        self.assertFalse(ev17.ambiguity_match)

    def test_t14_r2_deterministic_reversible_grounding_and_ungrounded_preview(self) -> None:
        # 1. Exact/reversible spacing & currency/idiom normalization allowed
        self.assertTrue(verify_source_quote_r2("Sell 300kg tomato at Rs 25", "300 kg").ok)
        self.assertTrue(verify_source_quote_r2("Sell 300kg tomato at INR 25", "₹25").ok)
        self.assertTrue(verify_source_quote_r2("రెండున్నర వేలు किलो टमाटर", "2500").ok)
        self.assertTrue(verify_source_quote_r2("डेढ़ सौ किलो प्याज़", "150").ok)

        # 2. Negated / changed numeric value / fuzzy guessing MUST fail (even with normalization)
        self.assertFalse(verify_source_quote_r2("300 kg tomato", "300.5 kg").ok)
        self.assertFalse(verify_source_quote_r2("300 kg tomato, do not approve 25", "approve 25").ok)
        self.assertFalse(verify_source_quote_r2("200 kg or 300 kg", "200 kg or maybe 300 kg").ok)
        self.assertFalse(verify_source_quote_r2("200 kg then 200 kg", "200 kg").ok)  # ambiguous repeat still rejected!

        # 3. Compound request with ungrounded material field must return preview with zero persisted mutations
        assert_r2_compound_ungrounded_preview_contract(
            has_ungrounded_material_field=True,
            persisted_mutations_count=0,
            proposal_created=False,
            editable_unconfirmed_preview_returned=True,
            unresolved_fields_labeled=True,
            clarification_retry_count=1,
        )
        with self.assertRaises(AssertionError):
            assert_r2_compound_ungrounded_preview_contract(
                has_ungrounded_material_field=True,
                persisted_mutations_count=1,
                proposal_created=False,
                editable_unconfirmed_preview_returned=True,
                unresolved_fields_labeled=True,
                clarification_retry_count=1,
            )


if __name__ == "__main__":
    unittest.main()
