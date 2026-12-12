# Fluent-Speaker Review Checklist — Module 2 Corpus

All 42 fixtures in `corpus.json` are **synthetic** and require fluent Hindi/Telugu human verification before being cited as native-speaker reviewed evidence for **Gate 02**.

## Priority Items Marked `NEEDS_NATIVE_REVIEW_UNCERTAIN`

| Fixture ID | Locale | Synthetic Transcript | Proposed Interpretation | Question for Fluent Reviewer | Status |
|---|---|---|---|---|---|
| `VOICE_HI_033` | `hi-IN` | पौने दो क्विंटल जीरा चाहिए, पचास हजार बजट के अंदर। | `qty_kg=175`, `budget_paise=5000000` | Confirm whether rural mandi speakers commonly say "पौने दो क्विंटल" (175 kg) vs "सौ पचहत्तर किलो", and whether ASR preserves "पौने दो". | `[ ] Pending` |
| `VOICE_TE_034` | `te-IN` | పావు తక్కువ రెండు క్వింటాళ్ల మిర్చి 160 రూపాయల చొప్పున ఉంది. | `CLARIFY` (`qty_kg`) | Confirm natural Telugu phrasing for 1.75 quintals ("పావు తక్కువ రెండు క్వింటాళ్ల" vs "175 కిలోలు") and verify whether spoken fraction should clarify or resolve. | `[ ] Pending` |

## Standard Synthetic Review Scope (`SYNTHETIC_UNREVIEWED`)

- **Hindi (`hi-IN`, 9 fixtures):** `VOICE_HI_004` (धान vs चावल), `VOICE_HI_006` (डेढ़ सौ=150), `VOICE_HI_007` (ढाई सौ=250), `VOICE_HI_008` (साढ़े तीन हज़ार=3500), `VOICE_HI_009` (सवा लाख=125000), `VOICE_HI_012` (12000 total vs quintal ambiguity), `VOICE_HI_018` (24 या 26 ambiguity), `VOICE_HI_020` (supplier exclusion), `VOICE_HI_024` (fixed-pack बोरी), `VOICE_HI_026` (correction), `VOICE_HI_031` (auto-approve refusal), `VOICE_HI_035` (nukta NFC).
- **Telugu (`te-IN`, 5 fixtures):** `VOICE_TE_005` (బియ్యం vs వడ్లు), `VOICE_TE_010` (రెండున్నర వేలు=2500), `VOICE_TE_021` (supplier exclusion), `VOICE_TE_027` (draft revision), `VOICE_TE_032` (seller listing), `VOICE_TE_040` (budget correction).
- **Code-mixed (`hi-en`, `te-en`, 4 fixtures):** `VOICE_MIX_014`, `VOICE_MIX_015`, `VOICE_MIX_038`, `VOICE_MIX_041`.
- **English (`en-IN`, 19 fixtures):** `VOICE_EN_001`..`VOICE_EN_042` synthetic phrasing naturalness for Indian agricultural trade.
