# Module 2 — Multilingual Extraction Verification

Governing contract: **C09**, **B16**, **C15**, **Gate 02**.

## Contents

- `corpus.json`: 42 synthetic multilingual transcript fixtures across `en`, `hi`, `te`, and `mixed` (`hi-en`, `te-en`), including all frozen Indian numeric idioms (`डेढ़ सौ=150`, `ढाई सौ=250`, `साढ़े तीन हज़ार=3500`, `सवा लाख=125000`, `రెండున్నర వేలు=2500`), rice vs. paddy, bags/crates, fixed packs, negation, supplier exclusions, contextual corrections, cancellation, late-response generation checks, and unsupported auto-authorization requests.
- `schema.py`: Strict corpus validator checking schema, duplicate IDs, NFC `source_quote` substring presence, and internal consistency.
- `evaluator.py`: Compares externally supplied `ExtractionOutput` records against `corpus.json` (normalized fields, numeric role binding, Unicode NFC boundary `source_quote` verification, repeated-quote disambiguation, unchanged-field protection, stale generation protection, prohibited mutation detection, first-pass vs. post-clarification accuracy).
- `REVIEW_CHECKLIST.md`: Fluent-speaker human-review checklist for Hindi and Telugu transcripts.

## Important Boundaries

- **All fixtures in `corpus.json` are synthetic** (`SYNTHETIC_UNREVIEWED` or `NEEDS_NATIVE_REVIEW_UNCERTAIN`). None are claimed as native-speaker verified.
- No duplicate production NLU parser is implemented here, and no external Gemini / Google STT / Google TTS calls are executed.
- Provider accuracy and latency remain `NOT RUN` until actual C1 Wishu outputs are supplied via `--outputs`.

## Commands

```bash
# Validate corpus schema
python -m verification.voice.evaluator

# Evaluate supplied Wishu outputs JSON
python -m verification.voice.evaluator --outputs path/to/outputs.json

# Run Module 2 unit tests
python -m unittest discover -s verification/voice -p "test_*.py" -v
```
