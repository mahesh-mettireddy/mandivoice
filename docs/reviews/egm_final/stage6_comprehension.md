# Stage 6 comprehension test of README.md

Reviewer: Comprehension Goldfish, Mode REVIEW, fresh context. It read only `README.md`. The persona was passed in the prompt verbatim, because the reviewer could not open files outside the workspace on the first try. No document standard was used.

**What this proposes**

MandiVoice is a voice-first assistant for Indian farmers, traders and small businesses. A user speaks or types a goal. The agent looks up wholesale market prices and drafts a listing or a buying need. It then finds a counterparty and supports offers and counteroffers. A trade is recorded only after both users tap to approve the same terms. The README also covers how to run it (`docker compose up`, which downloads about 3.6 GB of models), what was tested, which languages are supported (none verified), known limits, safety rules, and how to develop and test it.

**How the existing system works, per this document**

A web app on port 8000 talks to a local language model (Qwen3-1.7B on llama.cpp) and to Whisper speech recognition, plus small Indic text-to-speech voices. The model picks a `{goal, action}` from a list that code has narrowed. Code builds and validates the arguments and runs the tool. Anything that changes state creates an approval card that the signed-in user must tap. A trade commits in one database transaction only when both parties approved the same "terms hash". The same transaction updates stock and writes the receipt. Prices come from Agmarknet through a public mirror, then fall back to a local cache, then a dated snapshot, then "unavailable". When the model is slow or not ready, the app falls back to "simple rules".

## Findings

1. **Major.** "What works" table, planner row. "Planner", "action", "goal", "held-out" and "native and Docker runs" are not defined. A reader can't tell what counts as a right action versus a right goal. The ranges ("29 to 30") are unexplained, and no denominator is given for goals. There is also no sign of whether about 83% on actions is good enough for the product. The README doesn't say where the 35 phrases come from, or in which languages.
2. **Major.** "Run it" and "Known limits", the "simple rules" fallback. The README never explains what these rules are, which requests they cover, or how they differ from the model path.
3. **Major.** "Safety design", first bullet. "A list that code has already narrowed" is vague. It doesn't say what the list is, what narrows it, or what the `{goal, action}` pair means. The reader isn't told that code builds the arguments from the user's words.
4. **Major.** "Terms hash" and "approval card". "Terms hash" is used without a definition (a hash of what fields?). "Approval card" first appears in Safety design. The text doesn't say what happens when the terms differ. Contact sharing "bound to the exact number shown" is unexplained.
5. **Major.** "Run it", memory and ASR statements. It reads "at least 4 GB", "about 8 GB disk", and "less than about 6 GB" triggers a slower mode. Known limits says the dev VM gets 3.8 GB. Together these mean the default Docker Desktop setup on an 8 GB machine gets the slow mode, but no section says so directly. The README also doesn't say what the 8 GB of disk covers.
6. **Major.** `ASR_ROUTES=`. The README says no `.env` is needed, then tells the reader to put a setting in `.env`. It doesn't say what the default value is, what turning it off does, or where `.env` lives.
7. **Major.** Test evidence. "Synthetic" is never defined. The only end-to-end deal runs used text, and no human speaker was tested, but the README also says "Speak or type a goal" works. A reader can't tell whether real microphone use works.
8. **Major.** Languages table. `experimental` and `unavailable` are not defined. Hindi "4 of 4 correctly" and Telugu "4 of 4 usable, with some wrong words" use different standards. "Usable" is undefined, and four phrases is a small sample. English "good on synthetic audio" has no numbers.
9. **Major.** Known limits, audit bullet. "65/100" gives no rubric, date or current-build result. It reads as a negative result with no resolution beyond a link.
10. **Major.** "Develop", the run without Docker. It gives no llama.cpp command or flags, and doesn't say what folder layout `MODELS_DIR` expects or how to get the models without Docker. It mixes bash and PowerShell syntax and assumes `uv` is installed.
11. **Major.** "Try it alone". "Follow the deal flow" refers to a flow that isn't listed in order. Registration fields aren't described, and neither is how a buyer finds a listing. "Visitor" is never defined.
12. **Major.** "Run it" says price questions work "as soon as the language model is ready". Known limits says they work through rules while the model is still preparing. The two statements conflict.
13. **Nit.** Agmarknet is explained only in Credits, near the end. "Mandi" is never explained, and "paise" isn't tied to rupees.
14. **Nit.** The three voices are not named. The README doesn't say whether the app works offline after the first download.
15. **Nit.** "Demo and deck" and "Specs and docs" are bare paths with no description of what each file holds.
16. **Nit.** The scope exclusions (no payments, no logistics, no KYC) are not stated up front. The README doesn't say that a counterparty is another registered user, or how a new user finds one in an empty marketplace.
