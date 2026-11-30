# Final zoom-out review: README.md at e1838c6

Reviewer: Goldfish, zoom-out persona (`zoom_out.md`, `zoom-out-standard.md`, both read). Fresh context, read-only except this file. Nothing was run: no app, Docker, servers or tests. Date: 2026-11-30.

Scope: `README.md` (whole file), checked against `docs/TEST_PLAN.md` run log, `docs/MODEL_EVALUATION.md` §7–8, `docs/DECISIONS.md` ADR-021–023, `docs/DEMO_SCRIPT.md`, `docs/deck/deck.html`, `docs/HACKATHON_COMPLIANCE.md`, `docker-compose.yml`, `.env.example`, `backend/app/agent/{planner,loop}.py`, `backend/app/config.py`, `backend/app/services/pending.py` and `frontend/src`.

Counts: **1 Blocker, 10 Major, 14 Nit.**

Most of the README is honest and matches the evidence. Backend tests (125), planner latency (9.43 s to 5.10 s), the direct-path timings (0.84–1.72 s), the 70 s restart figure, the 3.6 GB download and the language statuses agree with TEST_PLAN rows 278–279 and MODEL_EVALUATION §8. The problems are in the documents around the README (demo script, deck, compliance register) and in a few UI labels from the redesign that claim more than the code does.

---

## Blocker

### B1. The demo script tells the narrator to say the model chose the price lookup. On the shipped build it does not.
- **Evidence:**
  - `docs/DEMO_SCRIPT.md:25` says: Open "Show steps": "The language model chose the price lookup; code ran it."
  - The scripted phrase "What is the tomato price in Hyderabad" is a standalone price question with a known crop and no numbers, so it takes the direct path. `backend/app/agent/loop.py:99-109` sets `choice = planner.Choice("price", "get_market_prices", "rules")` and never calls the model.
  - On screen, "Show steps" will read `Plan 1: rules → get_market_prices` (`frontend/src/components/MessageBubble.tsx:50`). The pipeline will say "Direct price lookup" (`frontend/src/components/Pipeline.tsx:44`).
  - `README.md:41` and `README.md:78` say clear price questions skip the model.
- **Why it blocks:** the video is a submission artefact. Recorded from this script, it would make a false claim that the screen contradicts on camera. That breaks product rule 5 (honest claims). It is also the only microphone segment in the video.
- **Fix (documentation only, about 2 minutes):** replace the line with: *"Code recognised a plain price question and ran the read-only price lookup directly, without the model. The model picks the step in the selling and buying turns that follow."* If the video must show a model-chosen step on voice, use a microphone phrase that goes to the model, for example "I want to sell tomatoes". Check the trace shows `llm` before recording.

---

## Major

### M1. The deck disagrees with the README and the test plan, and the PDF repeats the old text.
- **Evidence:**
  - `docs/deck/deck.html:97` gives the planner score as "29 to 30 correct actions and 32 to 33 correct goals". The current Docker run is 31/35 and 31/35 (`docs/TEST_PLAN.md:278`, `docs/MODEL_EVALUATION.md:136`, `README.md:99`).
  - `deck.html:96` says the English voice round trip was "tool chosen by the model". That was true for the runs in TEST_PLAN rows 257 and 266, before the direct path existed. The same phrase now skips the model (see B1).
  - `deck.html:77` lists speech-in as "faster-whisper (small, CPU, INT8)" only. Hindi and Telugu use large-v3-turbo (ADR-022, `README.md:65-66`). The deck itself mentions the larger model at line 104.
  - `deck.html:78` says the model "returns only {goal, action}", which is the JSON form replaced by ADR-023.
  - Commit 072a48c says "deck updated with the measured numbers", but only line 137 changed.
- **Fix:**
  - Line 97: "31 of 35 correct actions and 31 of 35 correct goals in Docker with the current answer format (earlier runs 29–30 and 32–33)."
  - Line 96: "heard correctly, price lookup ran, reply returned (a clear price question skips the model)."
  - Line 77: "small for English, large-v3-turbo for Hindi and Telugu."
  - Line 78: "returns a goal and one action word."
  - Then re-export the PDF.

### M2. The README states a Docker speed figure that was never measured.
- **Evidence:**
  - `README.md:51` says that with 6 GB for Docker, "Hindi and Telugu recordings then take about 20 s, not about a minute. It also avoids reloading the model from disk after a recording."
  - `README.md:57` says all timings come from a 3.8 GB Docker VM and other machines were not measured.
  - The 21–29 s figure was measured outside Docker (`DECISIONS.md:131`, `README.md:118`).
  - The no-reload claim (`MODEL_EVALUATION.md:133`) has no run behind it.
- **Fix:** "Outside Docker, with memory to spare, Hindi and Telugu took 21–29 s per recording. A Docker VM with 6 GB has not been measured. It should avoid the one-minute times seen at 3.8 GB." Apply the same wording to MODEL_EVALUATION:133.

### M3. The README's test summary predates the UI judges will see.
- **Evidence:**
  - `README.md:106` cites the 4-test rehearsal "on build `c9dfd88`" and a later 15-case pass.
  - The run on the redesigned UI (TEST_PLAN row 279) is not mentioned. In that run, the 10 layout checks and the 4-test demo rehearsal passed 14 of 14.
  - `README.md:105` lists the rebuilds but stops before the redesign.
- **Fix:** add to line 106: "On the redesigned UI (final commit), 14 of 14 browser tests passed: 10 layout checks and the 4-test demo rehearsal (TEST_PLAN, last row)."

### M4. "Terms fingerprint" on the approval card is not a fingerprint of the terms.
- **Evidence:**
  - `frontend/src/components/ApprovalCard.tsx:40,77` shows `args_hash` under the label "Terms fingerprint" (`i18n_ui.ts:18,43,67`).
  - `backend/app/services/pending.py:28` hashes `user_id`, `pending_id` and `expires_at` together with the arguments. So the value differs for each person and for each card, even when the terms are identical.
  - The buyer approves through `TradeCard` (`InboxCards.tsx:56-90`), which shows no fingerprint at all.
  - `README.md:144` uses the word "fingerprint" for the trade's `terms_hash` and says both parties approve "that same fingerprint". A judge who compares the two windows will never see matching values.
- **Fix (strings only):** rename the label to "Card reference" in en/hi/te. The better fix is to show `terms_hash` on trade cards and on `TradeCard`, so both people see the same value. That needs a test run, so leave it for after the deadline.

### M5. The completed pipeline can mislabel what ran and shows only the first step.
- **Evidence:**
  - The direct path and the rules fallback both record `planner: "rules"` (`loop.py:109`; `planner.py` `rules_choose` returns source `"rules"`).
  - `Pipeline.tsx:44` shows "Direct price lookup" for any `rules` turn that ran a tool. For example, a listing drafted after the model timed out will read "Understood: Direct price lookup". The live view uses `path: "fallback"` correctly (`loop.py:145`), but the saved view does not.
  - `Pipeline.tsx:42-43` uses only `planner[0]` and `trace[0]`. A selling turn that runs the price tool and then drafts a listing shows only "Ran: Market prices".
  - `README.md:82` says Talk "keeps them under each answer with the real timings".
- **Fix:** in `loop.py`, record the direct path as `"planner": "direct"` and map `direct` in `Pipeline.tsx:44`. If there is no time to test that, change README:82 to "shows the first planning step and the first tool, with their timings".

### M6. The direct price path has no decision record and conflicts with the spec and ADR-023.
- **Evidence:**
  - R-LANG-04.1 (`requirements.md:220`) requires "dynamic agent tool execution chosen by the model through the validator … on both the visitor market flow and the signed-in flow".
  - `DECISIONS.md:139` (ADR-023) rejects "skipping the model for more turn types, because the model should keep choosing the step". Yet the visitor price flow, which is also the main voice demo, now skips the model.
  - No ADR records the direct path. ADR-021 (`DECISIONS.md:121`) still describes JSON-schema output, which ADR-023 replaced.
  - The engineering rules say to change the spec first.
- **Fix:** add ADR-024 "Direct price path". Record the measured gain (7.5 s to 0.93 s median), the trade-off against R-LANG-04.1, and that the visitor price flow no longer shows model routing. Mark ADR-021's output bullet "superseded by ADR-023". In HACKATHON_COMPLIANCE §1 item 6, state that the R-LANG-04 release gate is not met and that the project ships under R-LANG-04.5, labelled "working, not independently validated" (R-LANG-04.4 requires this report).

### M7. The claims register and the pre-submission gate were not updated for the final claims.
- **Evidence:**
  - `HACKATHON_COMPLIANCE.md:34` requires a `verified` row for every claim in the README, deck or video. There are no rows for the direct-path latency, the 5.1 s planner median, the automatic thread choice, the Hindi and Telugu timings, or the agent pipeline.
  - `:44` still says "66 passing".
  - `:60` lists LangGraph, which is not used (ADR-021).
  - `:64-71`: every pre-submission gate box is unticked.
  - `:11`: the R-LANG-04 gate is still open.
- **Fix:** add the missing rows with their TEST_PLAN and MODEL_EVALUATION references. Change 66 to 125. Remove LangGraph. Tick the gate items that are true and write "not done" next to the others. A blank gate two hours before the deadline reads as "never checked".

### M8. The new display font has no licence notice.
- **Evidence:** e1838c6 added `@fontsource/bricolage-grotesque` (`frontend/package.json`). It is imported at `frontend/src/index.css:2-4`, so the font files are bundled into the SPA. `THIRD_PARTY_NOTICES.md:33` lists only the Noto fonts. SIL OFL 1.1 requires the licence notice to ship with the font.
- **Fix:** change line 33 to "Fonts: Bricolage Grotesque, Noto Sans, Noto Sans Devanagari, Noto Sans Telugu through `@fontsource` (SIL Open Font License 1.1)."

### M9. The startup command for the model server changed after the last recorded full-stack run.
- **Evidence:**
  - c740193 rewrote the `llm` command (`docker-compose.yml:13-19`: `nproc`, shell arithmetic, `-t $T -tb $TB`).
  - It also changed the ASR thread default in `backend/app/config.py`, after the 125-test run (TEST_PLAN:278).
  - No TEST_PLAN row shows the `llm` container starting with the new command or the line it prints. `DECISIONS.md:141` and `README.md:57` say it was checked.
  - Row 279 says only "rebuilt Docker app image".
  - `docker compose up` is the only path judges will use.
- **Fix:** add a run-log row with the date, `docker compose logs llm | Select-Object -First 3` showing `llama-server: 8 CPUs seen, 4 threads, 8 batch threads`, and `pytest` on the final commit. If you cannot run it, say in README:57 that this command was not re-run at the final commit.

### M10. The large microphone on the welcome screen does nothing when tapped.
- **Evidence:**
  - The 220 px orb draws a microphone (`VoiceStage.tsx:80-85`). It is an `aria-hidden` canvas with no click handler (`VoiceStage.tsx:92`, `Talk.tsx:192`).
  - The working microphone is the smaller button in the composer (`Talk.tsx:249`).
  - `README.md:22` ("Tap the microphone") and `DEMO_SCRIPT.md:25` ("Tap the mic") send a first-time judge to the orb. Nothing happens, and voice looks broken.
- **Fix (docs, safe now):** "Tap the round microphone button at the bottom, next to the text box." Wrapping the orb in a button that calls `onMic` is a small code change, but it needs a Playwright re-run.

---

## Nit

- **N1.** `README.md:18` and `DEMO_SCRIPT.md:8` place the status line "above the microphone". It sits beside the mic, above the text box. It is small, and long text is cut off with an ellipsis (`index.css:235`), so "Ready · Tap and speak" can be truncated at 320 px. Fix: "next to the microphone button".
- **N2.** `README.md:53` ("the first answer after a restart … about 70 s") reads as if the delay comes after Ready. `README.md:42` and ADR-021 say the warm-up runs at start. Also, the 70 s was measured on a temporary server (`MODEL_EVALUATION.md:119,132`). Fix: "Reaching Ready includes about 70 s of prompt warm-up. Asking before Ready waits for it."
- **N3.** `README.md:98` does not say the 9.43 s and 5.10 s medians came from a temporary server (`-c 8192 -np 2`, `MODEL_EVALUATION.md:119`). `README.md:128` says "about 4 to 7 s", but the eval maximum was 11.5 s (`MODEL_EVALUATION.md:136`). Fix: "usually 4 to 7 s, up to about 12 s".
- **N4.** `README.md:136` uses the wrong example. The price-far-from-market warning is localized (`i18n.ts:39,76,113`). The English-only texts are the terms-changed, contact-changed, expired and superseded messages (`ApprovalCard.tsx:61-63,127`, `InboxCards.tsx:64`).
- **N5.** The `README.md:67` diagram says "returns {goal, action}", which looks like JSON. `README.md:78` credits the direct path to "the planner", but the agent loop does it (`loop.py:99`). Fix: "returns 'goal action'" and "the agent loop answers…".
- **N6.** The button names in the demo script and the README walkthrough do not match the UI:
  - `DEMO_SCRIPT.md:28` and `README.md:160` skip the "Approve and send…" button (`DealCards.tsx:67`) that comes before the approval card.
  - `DEMO_SCRIPT.md:29` and `README.md:161` say "Accept", but the button reads "Accept and prepare trade" (`i18n.ts:32`).
  - `DEMO_SCRIPT.md:29` says "the status becomes Committed", but the UI shows "Deal done. View receipt." (`InboxCards.tsx:85`).
- **N7.** The rehearsal timings in `DEMO_SCRIPT.md:39` (model step 4–12 s, card 14–24 s after stop) predate the direct path. Re-time or delete them.
- **N8.** `ApprovalCard.tsx:74` puts "Two-key approval" on every card, including single-person listing, offer and buying-need cards. The "Their approval" seal is hard-coded off (`:112`). Fix: show the kicker and the second seal only on trade cards.
- **N9.** The welcome tile "Qwen3 picks the step" (`i18n_ui.ts:9`) sits next to the example price button, which skips Qwen3. "Runs on this computer" (`i18n_ui.ts:6,8`) is false when the app is served through `PUBLIC_BASE_URL`. Fix: "on this server" and "Qwen3 picks the step for deals".
- **N10.** The price ticket's "N days old" is computed in the browser's local time (`MarketCard.tsx:24-30`), but the freshness badge comes from the server in IST. The two can disagree outside IST. The date also has no year (`:34`).
- **N11.** `TEST_PLAN.md:278-279` follow a bullet list (`:272-277`) with no table header, so GitHub renders them as raw pipe text. These two rows hold the evidence for the newest README claims. Fix: move them into the §4 table above.
- **N12.** `MODEL_EVALUATION.md:85-88` lists English, Hindi and Telugu as `unavailable`, but the app and README say `experimental`. `:99` gives the first-run download as about 2.0 GB, against 3.6 GB everywhere else.
- **N13.** `README.md:130` says a Cancel button appears while you wait. It appears only after 6 s (`Talk.tsx:42,231`).
- **N14.** Altitude: "Getting the best speed" (`README.md:37-57`) puts thread-count detail before "How it works". Judges reading top-down meet tuning knobs before the architecture. Move it below "Known limits", or cut it to the memory advice plus one line on the override keys.

---

## What this review did not check
- The deck PDF text was not compared with `deck.html`: `pypdf` is not installed and I did not install anything. The HTML has not changed since the PDF was re-exported in 072a48c. After M1, re-export the PDF and extract its text to confirm.
- No code was executed, so the runtime claims are checked against the recorded logs only.

## Verdict
Not fit to submit as-is, but close. The only blocker is one false sentence in the demo script (B1). If the video is recorded from that script, it will say on camera that the model chose a step the screen shows was taken by code. The README itself is largely accurate and properly hedged. Its main weaknesses are one unmeasured speed claim (M2) and a test summary that predates the final UI (M3). Most of the remaining risk sits around the README:
- the stale deck (M1);
- a missing font licence (M8);
- a compliance register and gate left untouched (M7);
- a missing ADR for the direct path, which now conflicts with R-LANG-04.1 (M6);
- two UI labels that overstate what the code does (M4, M5).

All of these except the optional code parts of M4, M5 and M10 are text edits that fit in about 45 minutes. After B1 is fixed and M1, M2, M3, M8 and M10 are applied, the submission is fit to send. The rest can be fixed or explicitly accepted in `DECISIONS.md`.
