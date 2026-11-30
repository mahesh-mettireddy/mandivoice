# Stage 5 zoom-out review of README.md

Reviewer: Goldfish (zoom-out persona), read-only. Target: `README.md`, lines 1 to 99 (whole file). I did not run the app, Docker, servers or tests. Evidence line numbers refer to the files as they stand now. Some checks were done with text searches only, and I say so where that limits the conclusion.

Objective of the README is clear (voice-first trade agent, hackathon theme, how to run), so the context check passes. The problems are in claim accuracy and omitted risks.

## Findings, worst first

### F1. Major. Test counts are stale and the stated run is not the latest recorded run
- README: the "Tests recorded on 2026-11-30" row says "112 backend tests and 13 single-worker browser tests".
- Evidence: `docs/TEST_PLAN.md` line 269 (the last run-log row, "Final submission pass") records "Backend 114 passed" and "`npx playwright test` (17 tests, one worker)". The 112 and 13 figures come from earlier rows (line 264 and 268) and from `docs/FINAL_QA_AUDIT.md`, which says those two suites "were not rerun in this follow-up". `docs/deck/deck.html` line 94 repeats 112 and 13.
- Why it matters: a judge who opens TEST_PLAN sees different numbers. The README claims every number maps to a recorded run.
- Fix: change the row to the latest recorded numbers (114 backend, 17 browser) or say which commit each number belongs to. Update deck.html and re-export the PDF so the deck matches. Do this after the final test run, not before.

### F2. Major. The README hides that the last full browser run was not clean
- README: "13 single-worker browser tests" with no caveat.
- Evidence: `docs/TEST_PLAN.md` line 269: in full 17-test runs the older voice test "failed once on its 120 s timeout" because earlier tests queued model calls (the model serves one request at a time). It passes alone. One English microphone run failed with "No connection to the server" right after the app container was recreated, "cause not found".
- Fix: add one sentence to the tests row or Known limits: the voice browser test is timing-sensitive on a CPU, it timed out once in a full run, and an unexplained connection failure occurred once after a container recreate. Also say how many runs of the full suite passed, using only what TEST_PLAN records.

### F3. Major. The README never says that no human voice has been tested in any language, including English
- README: the capability table says "Speak or type a goal ... Works" and "Visitors can ask prices by voice ... Works". The Languages table says "No human speaker tested" only for Hindi and Telugu. English is called "Speech recognition good on synthetic audio."
- Evidence: `docs/HACKATHON_COMPLIANCE.md` section 1 item 6 and claims register row 1 ("voice input verified only with synthetic English audio"; safe wording "not yet validated with human speakers"). `docs/TEST_PLAN.md` lines on Playwright all say "Synthetic speech only". `docs/FINAL_QA_AUDIT.md`: no successful real-speaker regional result on the rebuilt version. The product steering says voice-first needs one language validated with a real microphone before submission (R-LANG-04), and that is not met in the recorded evidence for the current build.
- Why it matters: this is the headline capability. A judge who reads "Works" and then tries a real microphone is the most likely disappointment.
- Fix: put one line directly above the capability table: "All voice results so far use synthetic (text-to-speech) audio on the dev machine. No human speaker has been recorded in any language on the current build." Change the two voice rows to "Works with synthetic English audio; not validated with human speakers". Say whether the earlier independent English microphone pass (FINAL_QA_AUDIT, original audit) applies, and note it was on an earlier build.

### F4. Major. Planner latency range is optimistic and omits the independent measurement
- README, Known limits: "one planning step took roughly 4 to 15 s inside Docker."
- Evidence: `docs/TEST_PLAN.md` line for the latency probe: min 6.7 s, median 7.5 s, max 14.3 s; planner eval p50 6.6 s, max 10.2 s. No Docker measurement near 4 s is recorded (3.4 s appears only in `docs/MODEL_EVALUATION.md` S-01, a native run on 2026-11-29). `docs/FINAL_QA_AUDIT.md`: an independent run saw the model step take 23.152 s and the result appear at 27.1 s. `docs/TEST_PLAN.md` also records 75 s for a call that missed the prompt cache.
- Fix: write "median 7.5 s, range 6.7 to 14.3 s over six warm turns; one independent run took 23 s; a cache miss took 75 s." Also state that the README's 25 s fallback means a slow turn can switch to rules mid-demo.

### F5. Major. "About 20 s per recording with 6 GB or more for Docker" has no recorded Docker measurement
- README: Run it section and both Hindi and Telugu rows.
- Evidence: `docs/MODEL_EVALUATION.md` S-02 records 21 to 29 s per clip, run natively with the app stopped (`scripts/asr_compare.py`). `docs/TEST_PLAN.md` records Docker runs only with a 3.76 GiB VM (58 s and 60 s). The dev machine has 7.9 GB total, so a 6 GB or larger Docker VM was never configured. The "keeps it loaded when the machine has 6 GB or more" path is not exercised by any recorded run. The 29 s upper end also exceeds "about 20 s".
- Fix: say "about 20 to 30 s measured outside Docker; not measured in Docker with 6 GB or more". Keep the "about a minute at 4 GB" line, which is backed.

### F6. Major. "Docker Compose from a fresh clone" row overstates the scope of what was run
- README: "Ran on the dev machine: built, downloaded and checked models, two-user trade committed."
- Evidence: `docs/TEST_PLAN.md`: the true fresh clone was commit `86a3f86`. Later checks were `git pull; docker compose build; docker compose up -d` in `_fresh` with models already in the volume (cold start about 4.5 min). The submitted HEAD is `2d2d89b` (git log). `docs/HACKATHON_COMPLIANCE.md` row 6: "Not tested on a second machine." `docs/FINAL_QA_AUDIT.md` says the running image commit was not independently attested.
- Fix: name the commit of the last full fresh-clone run and add "not tested on a second machine or on a clean Docker host". If time remains, do one more fresh clone at the final commit and record it. Do not claim it until recorded.

### F7. Major. First-start time is understated and inconsistent with the evidence
- README, Known limits: "the language model needs about two minutes to read its prompt."
- Evidence: `docs/TEST_PLAN.md`: cold start to Ready, models already in the volume, about 4.5 min. `docs/FINAL_QA_AUDIT.md` flags that the script said about two minutes while the test plan says 4.5. The README also never gives a total first-run time including the 3.67 GB download (no download duration is recorded anywhere I found). `docs/DEMO_SCRIPT.md` line 4 says "several minutes".
- Fix: "about 4.5 minutes from start to Ready with models already downloaded; the first run adds the 3.6 GB download, whose duration depends on your connection and was not timed." Say that voice should not be tried before the status line reads Ready.

### F8. Major. The README's claim that price questions work before the LLM is ready is not tied to evidence
- README: "Price questions work as soon as the language model is ready" (Run it) and "Price questions still work through simple rules" (Known limits). These two sentences also disagree: one says after the model is ready, the other says before.
- Evidence: I found no row in `docs/TEST_PLAN.md` that tests a price question while the LLM is still preparing. The rules fallback is recorded only for the 25 s planner timeout (audit fix MV-01..13 row).
- Fix: either cite a recorded test of price questions during "preparing", or delete the claim. Remove the contradiction.

### F9. Major. Cross-document contradiction: HACKATHON_COMPLIANCE claims register still says key README claims are "unverified"
- README: "No mock data" section (asserted flatly); safety section says commit is atomic; capability table says it works.
- Evidence: `docs/HACKATHON_COMPLIANCE.md` section 3: "No mock data ... unverified"; "Exactly-once commit under concurrency ... unverified" (TEST_PLAN line for 66 tests says it was run); "Runs on a laptop CPU, no GPU ... unverified"; "First-start download ... about 2 GB (estimate)" while README says 3.6 GB and `models.lock.json` sums to 3,666,542,562 bytes. Section 5 checklist is entirely unticked, including "Every claim in README ... maps to a verified row". Row 3 (300 lines original code) says "not started" and `scripts/loc_count.py` does not exist in the repo.
- Why it matters: the project's own rule (product steering rule 5) is that README claims are limited to what the register marks verified. Today the register contradicts the README on at least four points.
- Fix: update the register rows to verified with the TEST_PLAN row as evidence, or soften the README. For "No mock data", cite a recorded import-lint or static test (TC-ZMD) or soften to "no mock data by design; fixtures only under backend/tests". Correct 2 GB to 3.6 GB. Create or drop `loc_count.py` and the row.

### F10. Major. "Independent audit ... scored the earlier build 65/100" is presented without the later verdict
- README, Known limits last bullet.
- Evidence: `docs/FINAL_QA_AUDIT.md` follow-up verdict: "CONDITIONAL GO for an English-voice demo with typed Hindi and Telugu", with fixes not rerun in the follow-up. The README gives only the low score, which is honest, but a reader cannot tell the current status. The README also does not say the follow-up did not rerun the full suites.
- Fix: add: "A follow-up check on the rebuild gave a conditional go for an English voice demo with typed Hindi and Telugu; it spot-checked layout and prices and did not rerun the full suites."

### F11. Major. The Hindi and Telugu rows blend a synthetic-audio score with an unqualified status of "uses the larger model"
- README Languages table, Hindi: "heard 4 of 4 phrases correctly". Telugu: "4 of 4 phrases were usable".
- Evidence: `docs/MODEL_EVALUATION.md` S-02: eleven phrases total, synthetic voices from the project's own TTS (same author's models), so the audio is cleaner than a microphone. Hindi turbo similarity 0.90 to 1.00, "20" written as a word. Telugu similarity 0.72 to 0.90, one "500" came out as a different number word. `docs/TEST_PLAN.md` also records one Telugu run that returned garbage at avg_logprob -0.51 in Docker.
- Why it matters: a wrong number word for quantity is the most damaging failure for a trade app. "Usable" hides it.
- Fix: write "4 of 4 on synthetic TTS audio; in Telugu one clip gave a wrong number word and one later Docker run gave looping text. Confirm every number on the card." Say that the same project's text-to-speech voices produced the test audio.

### F12. Major. Unused cloud API key setting appears in compose and `.env.example`, which conflicts with the "no API key" message
- README: "No API key, no `.env`" and "Optional settings are listed in `.env.example`."
- Evidence: `docker-compose.yml` passes `GEMINI_API_KEY`; `.env.example` lists it; `backend/app/config.py` line 61 reads it. A text search of `backend/app` found no other use. So it is a dead setting. It invites a judge to think a cloud model is involved and it goes against the architecture steering (no extra services) and YAGNI.
- Fix: remove it from `docker-compose.yml`, `.env.example` and `config.py`, or document what it does and mark it not used in this submission. Removing is simpler. (I searched text only, not behavior.)

### F13. Nit. The "Develop" commands and layout differ from the project's stated commands
- README Develop: `cd backend && uv sync && uv run pytest -q`. Steering `tech` rule uses `.venv\Scripts\python.exe -m pytest tests -q`, and TEST_PLAN run rows use that form. The README form was never recorded as run. A text check found `backend/uv.lock` and `frontend/package-lock.json` listed in the file tree only partially; I could not confirm both exist because the file listing timed out.
- Fix: run the README's three Develop commands once on a clean checkout and record the result in TEST_PLAN, or state "commands as run: ..." using the recorded form. Also confirm `uv.lock` is present.

### F14. Nit. "Run the app without Docker" is untested and incomplete
- README: start llama.cpp on port 8080, then `uvicorn app.api.app:app` with `MODELS_DIR`. The Dockerfile CMD (line 34) uses the same module path, so the target is right. But the README does not say the frontend must be built first (the app serves the compiled SPA), nor which env var points to the LLM URL, and no TEST_PLAN row records a non-Docker start of the final build.
- Fix: add "run `npm run build` first" and the LLM URL variable, or mark the section as unverified.

### F15. Nit. Requirements a judge checks are not mentioned in the README
- Evidence: `docs/HACKATHON_COMPLIANCE.md` rows 4, 10, 13: organizer Docker template "blocked on template", video "owner action", Wispr Flow usage evidence "your action". The README links the deck and a demo script but not a video, and says nothing about how Wispr Flow was used.
- Fix: add the YouTube link once it exists, and a one-line honest statement of how Wispr Flow was used, only after the evidence is collected. Do not add the line without evidence.

### F16. Nit. Hardware and disk requirements are partly unmeasured
- README: "about 8 GB disk". Evidence: no recorded disk measurement in TEST_PLAN or COMPLIANCE. Models alone are 3.67 GB per `models.lock.json`, plus two images and Python and Node layers.
- Fix: measure `docker system df` after a fresh build and state it, or say "at least 8 GB, estimate".

### F17. Nit. Safety section states rules as facts without pointing to tests
- README Safety design: "the model never sees user ids ... other users' free text", "Trade terms never change".
- Evidence: TEST_PLAN line for the 66-test row cites TC-AGT-17/18 and leak tests, which support the first. I did not find a test id for trade terms immutability in what I read.
- Fix: add test ids (TC-AGT-17/18, TC-TRD-06..08) in parentheses, and cite a test for immutability or drop the sentence.

### F18. Nit. Minor wording
- "Spoken replies in English, Hindi, Telugu: Works with synthetic round trips." The round trips recorded checked the heard text and chosen tool. `docs/MODEL_EVALUATION.md` S-04 says TTS quality is unreviewed and no native speaker listened. Fix: "voices run; audio quality not reviewed by a native speaker."
- "Contact sharing ... Works, covered by tests." Name the tests or the TEST_PLAN row.
- The README title block says Apache-2.0 while models are CC-BY-4.0 and eSpeak NG is GPL (COMPLIANCE section 4). The credits section points to THIRD_PARTY_NOTICES, which is enough; add "voices are CC-BY-4.0" in the Credits line so attribution is visible without opening another file.

## Things I checked that hold
- 3.6 GB model size matches `models.lock.json` (3,666,542,562 bytes across six entries).
- Planner numbers (29 to 30 of 35 actions, 32 to 33 goals) match TEST_PLAN and MODEL_EVALUATION S-01.
- `ASR_ROUTES=` empty turns off the larger model per `.env.example` and `docker-compose.yml`. The Hindi and Telugu timing at a 4 GB VM (58 s and 60 s) matches TEST_PLAN.
- The `llm` port is only exposed internally (`expose`), as stated.
- The English, Hindi and Telugu status labels agree with the compliance doc (none verified).
- Uvicorn runs one worker, matching TC-PLAT-09.

## Count
Blocker: 0. Major: 12 (F1 to F12). Nit: 6 (F13 to F18). Total 18.

Priority if time is short: F3, F1 and F9 first (they are claim honesty), then F7 and F6 (first-user experience), then F12 (a one-line deletion).
