# Stage 7 style review (Style Goldfish, Mode: REVIEW)

Files: `README.md` (whole), `docs/DEMO_SCRIPT.md`. Read-only review. Line numbers are as read.
The files are mostly plain and honest. The findings below are about claims stronger than the evidence, mixed terms and a few hard spots for non-native readers.

## README.md

### 1. Major, line 3 ("finds real wholesale prices")
"Real" is vague. The data are reported Agmarknet reference prices (a mirror, possibly days old), not live or buyer prices. The product rules say so.
Replacement: "The agent finds reported wholesale market prices (Agmarknet), drafts a listing or a buying need, finds a counterparty, helps you negotiate, and records a trade only after **both people tap to approve identical terms**."

### 2. Major, line 3 ("finds a counterparty") and table line 28 ("Ran end to end ... Telugu and Hindi, text input")
The intro promises a voice-first flow. The end-to-end trade was only typed, and the only microphone language shown is English. A judge reads "You speak a goal" as proven.
Replacement for the first sentence: "You speak or type a goal." Add after line 3: "Speech is tested on English with a real microphone path; Hindi and Telugu trades were run with typed text (see Languages)."
Action: CALIBRATE.

### 3. Major, line 40 (Languages table, English: "Speech recognition good on synthetic audio")
"Good" is a subjective judgment with no number. The evidence is synthetic audio only.
Replacement: "Speech recognition: correct on the synthetic test phrases (see `docs/MODEL_EVALUATION.md` for counts). No human speaker tested."
Action: CALIBRATE. Also, the demo script says English is shown by microphone; clarify whether that is a real person or synthetic audio.

### 4. Major, line 27 (planner "29 to 30 right actions, 32 to 33 right goals")
A range with no unit is hard to read. Readers cannot tell what the range means (two runs?).
Replacement: "Planner on 35 held-out phrases: 29 to 30 correct actions and 32 to 33 correct goals across the native and Docker runs." Also write "held-out" as "phrases not used while tuning".

### 5. Major, line 29 ("Contact sharing ... Works, covered by tests") and line 30 ("Visitors can ask prices by voice, rate-limited | Works")
"Works" has no named evidence, and the visitor voice claim is not shown in the demo. Say what was run.
Replacement: "Covered by automated tests (`docs/TEST_PLAN.md`)." and "Covered by automated tests. Not shown in the demo." Use the exact test ids if they exist. If the visitor voice path was not run with a microphone, state that.
Action: CALIBRATE.

### 6. Major, line 31 ("Spoken replies ... Works with synthetic round trips")
"Synthetic round trips" is jargon. Replacement: "Spoken replies in English, Hindi and Telugu are generated. They were checked by playing the speech back into the recognizer, not by a human listener."

### 7. Major, line 63 ("an outside tester scored the earlier build 65/100")
A bare score without the scale, tester and date can read as marketing or as a defect. Replacement: "An outside tester scored an earlier build 65 out of 100 on an acceptance checklist. The findings and fixes are in `docs/reviews/ACCEPTANCE_AUDIT.md`." Keep it, but name the scale.

### 8. Major, line 17 ("The first start downloads about 3.6 GB ...") vs line 19 ("about 8 GB disk")
Check that 3.6 GB matches `models.lock.json`. Also "Price questions work as soon as the language model is ready" conflicts with line 57 ("Price questions still work through simple rules" while the model prepares). Two different statements of when price questions work.
Replacement for line 17 ending: "Price questions work once the language model is ready, and through simple rules while it is still preparing (see Known limits)."

### 9. Nit, line 21 ("about a minute instead of about 20 s")
Mixed "a minute" and "20 s". Replacement: "about 60 s instead of about 20 s."

### 10. Nit, line 21 ("Set `ASR_ROUTES=` (empty) in `.env` to turn the larger model off.")
Contradicts line 7 "no `.env` needed" only if read carelessly, and does not say what the user loses. Replacement: "To turn the larger model off, set `ASR_ROUTES=` (empty) in `.env`. Hindi and Telugu then use the small model, which gave poor results."

### 11. Nit, line 19 ("A browser microphone needs `localhost` or HTTPS.")
Replacement: "The browser allows the microphone only on `localhost` or an HTTPS address."

### 12. Nit, line 25 ("What works (and how we know)")
Heading is chatty. Replacement: "Verified behavior and evidence". Also "Everything below was run" is stronger than rows saying "covered by tests". Replacement: "Everything below was run or tested on a dev machine".

### 13. Nit, line 34 ("Tests recorded on 2026-11-30 | 112 ... 13 single-worker browser tests")
"Single-worker" is unclear. Replacement: "13 browser tests run one at a time (Playwright, Chrome, synthetic English microphone)". Add a pass count if all passed ("112 passed").

### 14. Nit, line 38 ("Languages (honest status)")
"Honest" is a self-praise word. Replacement: "Language status".

### 15. Nit, lines 42 and 43 (Hindi/Telugu rows)
The "20 s ... a minute" text repeats the Needs paragraph. Replacement: "Recording time depends on Docker memory (see Run it)." Also "4 of 4 phrases were usable, with some wrong words": define "usable". Replacement: "4 of 4 phrases were understandable, but some words were wrong". "Looping garbage" is informal: "repeated meaningless text".

### 16. Nit, line 49 ("Known limits (2026-11-30)") and line 52 ("Memory" bullet)
The Memory bullet is one very long sentence with four clauses. Replacement: "Docker Desktop gives its VM half of the machine's RAM by default (3.8 GB on the 8 GB dev machine). Under 6 GB, the app runs the large Hindi and Telugu recognizer in a short-lived process. This keeps memory for the language model. The app also loads only the English voice at start. It refuses to start the large model if it would not fit."

### 17. Nit, line 52 ("recognizer") vs "speech recognition", "ASR", "larger Whisper model", "large Hindi and Telugu recognizer"
Several names for one thing. Pick "speech recognition model" and use it everywhere.

### 18. Nit, line 54 ("Hindi and Telugu speech: ... now use the larger model")
"Text that still looks like a loop is rejected" is vague. Replacement: "The app rejects text that repeats itself and puts the words in the edit box for you to fix."

### 19. Nit, line 59 ("The model only returns `{goal, action}` ...")
Fine, but "narrowed" is odd for non-native readers. Replacement: "from a list of allowed actions that code selects first."

### 20. Nit, line 75 (Develop: "Run the app without Docker ...")
Dense. Split: "1. Start a llama.cpp server on port 8080 with `Qwen3-1.7B-Q4_K_M.gguf`. 2. From `backend/`, run `uvicorn app.api.app:app` with `MODELS_DIR` set to your models folder."

### 21. Nit, line 84 (Try it alone)
"Try it alone" is ambiguous. Replacement: "Try it with two users on one machine".

### 22. Nit, line 83-84 vs. product rule
Mixed term "listing" / "buying need" / "requirement". Use "buying need" in the README and do not introduce "requirement".

## docs/DEMO_SCRIPT.md

### 23. Blocker, lines 15 and 29 (English by real microphone) versus "Rehearsal: transcript exact"
The presenter reads this aloud. Line 15 says "English is the only language shown by microphone". The README says the microphone test used synthetic audio. If the presenter speaks live, the video shows a human speaker. The experimental sentence at line 16 says "only tested with synthetic audio, not with human speakers" while the video shows a human using the English microphone. This reads as a contradiction to a judge.
Replacement for line 16: "Say once: 'English speech worked in this recording. Hindi and Telugu speech recognition is experimental. It was only tested with synthetic audio, not with human speakers. No language is marked verified.'" Also state in the README whether English was tested with a human speaker.

### 24. Major, line 8 ("wait for Ready")
"4 GB Docker VM ... several minutes" is vague and contradicts README line 57 ("about two minutes"). Replacement: "On a 4 GB Docker VM this takes about two minutes after the models download, and the first download takes longer. Wait one more minute." Keep one number across both files.

### 25. Major, line 29 (Talk row, 0:10-0:50)
The row is one 120-word cell and it is the longest spoken part. A presenter cannot read it aloud. Also, "Rehearsal: transcript exact, ₹18 per kg ..." sits inside a "Say / do" cell, although line 12 says not to read numbers from the script. Move rehearsal numbers to a separate "Rehearsal notes (do not read)" list. Replacement text for the spoken part: "Tap the mic, say 'What is the tomato price in Hyderabad', tap stop. Read the card: crop, place, price per kg, freshness, report date, number of markets. Say: 'These are reported market prices, not buyer offers.' Open Show steps."

### 26. Major, line 29 / timeline fit
The title says "under 3 minutes", but the table ends at 3:00 and the shortened-wait rule means timestamps are not real. Replacement title: "Demo video script (about 3 minutes, with waiting time cut)".

### 27. Major, line 37 ("Say 'no payment was processed'")
Replacement: "No payment is made in this app." The original is a past-tense claim about this run only.

### 28. Major, line 38 ("The model proposed. Both people approved.")
Fine in meaning. But "Hindi and Telugu speech is experimental" repeats line 16. Allow it, since it is the closing. Replacement: "The model proposed. Both people approved. Hindi and Telugu speech recognition is experimental."

### 29. Nit, line 11 ("Read the card on screen")
"Read" is used for "say aloud". Replacement: "Say the numbers shown on the card."

### 30. Nit, line 12 ("A price from 29 November is 'reported on 29 November', not 'today's'. The card says Recent or Today.")
Replacement: "If the card says Recent, say 'reported on <date>'. Say 'today' only if the card says Today."

### 31. Nit, line 18 ("Put a caption 'waiting time shortened' on every cut.")
Replacement: "Add the caption 'Waiting time shortened' at every cut."

### 32. Nit, line 5 ("remove the data volume (`<project>_mandi-data`)")
Add the command: `docker volume rm <project>_mandi-data`. Without it a non-expert guesses.

### 33. Nit, line 24 (Setup 4: "Microphone allowed in the normal window. Quiet room.")
Fragments. Replacement: "Allow the microphone in the normal window. Use a quiet room."

### 34. Nit, line 36 ("Window 1: Deals ... The offer is in the inbox")
"Inbox" is not a term used elsewhere. Replacement: "The offer appears in the Deals tab."

### 35. Nit, lines 33-34 (seller/buyer rows)
Rehearsal timings ("card in about 18 s", "match in about 9 s") sit in the spoken cell. Move them to the rehearsal notes list (see finding 25).

### 36. Nit, line 41 (final paragraph)
"Do not cut it" conflicts with line 18 only if the wait is long. Replacement: "Show this message, fix the words, and send. Do not cut the message or the correction."

## Terms to unify
- "listing reference" (demo) vs "listing" (README): fine, but define once.
- "buying need" (README) vs "requirement" (product docs): use "buying need".
- "language model" vs "model" vs "planner": say "language model" first, then "the model".
- "recognizer" / "speech recognition" / "ASR": use "speech recognition".
- "experimental" is used consistently. Keep it.

## Counts
Blocker: 1 (finding 23). Major: 13 (findings 1-8 and 24-28). Nit: 22 (findings 9-22 and 29-36). Total 36.
