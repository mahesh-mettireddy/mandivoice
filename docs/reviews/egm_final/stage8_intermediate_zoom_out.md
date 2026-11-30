# Stage 8 intermediate zoom-out review of README.md

Reviewer: Goldfish (zoom-out persona), read-only. Target: `README.md`, whole file (122 lines). Both the persona file and the zoom-out standard opened normally. Nothing was run. Where I checked code, I read it and did not execute it. Line numbers are as the files stand now. `git status` shows README, code, deck and docs changes are uncommitted.

## What is wrong (short list)

1. The tests row (README.md:43) states numbers that no recorded run contains: "116 backend tests", "passed in three runs", "16 passed". `docs/TEST_PLAN.md:269` (the last run-log row) says 114 backend tests and two separate runs, and gives no "16 passed" figure. This is the same class of error the Stage 5 and Stage 7 reviews flagged, now with different wrong numbers.
2. README.md:31 says "No human speaker has been tested in any language". `docs/FINAL_QA_AUDIT.md:26` and the "Human language" table at lines 55 to 57 record an independent tester using a microphone in English (passed), Hindi and Telugu (failed) on the earlier build. README.md:64 mentions that tester. The README contradicts itself.
3. The README, the code changes (cancel by voice, all voices downloaded), the deck and the PDF are uncommitted. The last Docker runs in the test plan predate both code changes. A judge who clones the repo gets commit `2d2d89b`, not this README.

## 1. Earlier Blocker and Major findings

Only one earlier Blocker exists (Style #23). It concerns `docs/DEMO_SCRIPT.md`, not the README. It is marked Not applicable here.

| Review and finding | Status | Note |
|---|---|---|
| Zoom-out F1 test counts stale | Not addressed | README now says 116 and "three runs"; TEST_PLAN says 114 and two runs. See new finding N1. |
| Zoom-out F2 last browser run not clean | Partly | The timeout and the "No connection" failure are now disclosed (README.md:43, 63). "16 passed" is not in TEST_PLAN. |
| Zoom-out F3 no human voice stated | Partly | Disclosed (README.md:31), but it now conflicts with the independent audit. See N2. |
| Zoom-out F4 latency range optimistic | Addressed | README.md:59 gives 4 to 23 s warm, 55 to 75 s cold, median 7.5 s. Matches TEST_PLAN and the audit. |
| Zoom-out F5 20 s at 6 GB not measured in Docker | Addressed | Rows say 20 to 30 s outside Docker, about a minute at 4 GB. |
| Zoom-out F6 fresh-clone scope | Partly | "Dev machine only; not tried on a second machine" added. The commit of the fresh clone (`86a3f86`, later `b461180` pull) is not named, and the current tree was never fresh-cloned. See N3. |
| Zoom-out F7 first-start time | Addressed | README.md:15 says about 5 minutes after download; matches TEST_PLAN 4.5 min and COMPLIANCE row. |
| Zoom-out F8 price questions before the model is ready | Partly | The contradiction is gone. The claim (README.md:21) still has no run-log row for the "not ready" path. See N6. |
| Zoom-out F9 compliance register contradicts README | Addressed | COMPLIANCE row 47 now says 3.6 GB and 4.5 to 5 min. Remaining "unverified" rows (lines 41 to 43) are marked "not claimed". |
| Zoom-out F10 audit score without later verdict | Addressed | README.md:64 gives 65/100 and the conditional go. |
| Zoom-out F11 Hindi and Telugu synthetic scores | Addressed | Synthetic origin, wrong words and looping small-model text are stated. |
| Zoom-out F12 unused `GEMINI_API_KEY` | Partly | Removed from `docker-compose.yml` and `.env.example`. Still read in `backend/app/config.py:61`. See N4. |
| Catalyst 1 planner latency on price questions | Addressed | Resolved by the disclosure option the review offered (README.md:59). |
| Catalyst 2 Hindi and Telugu timing and Docker memory | Addressed | README.md:23 gives the 6 GB setting and the minute-long case. |
| Catalyst 3 first-start expectation | Addressed | Wait-for-Ready step and time in README.md:13 to 15. |
| Catalyst 4 provenance of "works" and the audit verdict | Addressed | Synthetic definition at line 31, audit follow-up at line 64. |
| Comprehension 1 planner terms undefined | Partly | The planner row is in plain words; "right step" and "right goal" are still not defined. |
| Comprehension 2 what "simple rules" are | Partly | README.md:21 says "simple keyword rules" and that the app says so; coverage is not described. |
| Comprehension 3 "narrowed" list | Addressed | README.md:67 says what the model returns and who builds the list. |
| Comprehension 4 terms hash, approval card, contact sharing | Addressed | Defined at lines 68 and 74. |
| Comprehension 5 memory and disk | Addressed | Lines 23 and 61. |
| Comprehension 6 `ASR_ROUTES` in `.env` | Addressed | No longer in the README. |
| Comprehension 7 "synthetic" undefined | Addressed | Line 31. |
| Comprehension 8 status terms and "usable" | Addressed | Defined in the Languages section. |
| Comprehension 9 65/100 without context | Addressed | Line 64. |
| Comprehension 10 non-Docker run | Partly | `MODELS_DIR` layout and flags pointer given; the LLM URL setting is not named. See N5. |
| Comprehension 11 "Try it alone" unclear | Addressed | Numbered five-step recipe (lines 81 to 87). |
| Comprehension 12 price-question contradiction | Addressed | One statement remains (line 21). |
| Design critic F1 cancel by voice has no card | Addressed | `services/proposals.py:15,49-54` adds the tool and a hash check. Test `test_audit_fixes.py:313` covers card then tap. Not run in Docker. |
| Design critic F2 voices not downloaded under 6 GB | Addressed | `models/manager.py:138-143` downloads every voice. Test at `test_audit_fixes.py:334`. README.md:61 says the others "load on first use". Not run in Docker. |
| Design critic F3 test counts vs TEST_PLAN | Not addressed | Same as Zoom-out F1. |
| Design critic F4 unavailable languages are selectable | Addressed | Languages section now says selectable, untested recognizer, English replies. |
| Design critic F5 transcripts stored | Addressed | README.md:77 states it. |
| Design critic F6 behaviours judges will hit | Partly | Data retention and `APP_PORT` covered. Host allow-list, English-only warning text on Hindi and Telugu cards, default offer values, expiry times: not mentioned. See N7. |
| Structural 1 test counts | Not addressed | Same as above. |
| Structural 2 download size 2 GB vs 3.6 GB | Addressed | COMPLIANCE row 47 updated. |
| Structural 3 first-start in one place | Addressed | See Catalyst 3. |
| Structural 4 quick path and non-goals | Partly | "Not included" line added at line 9. "Try it alone" is still near the bottom (line 81), after Safety and Develop. |
| Structural 5 port and data reset | Addressed | `APP_PORT` and the volume reset at line 25. |
| Structural 6 Develop prerequisites | Partly | Prerequisites named (uv, Node 22; Dockerfile uses `node:22`). One block still mixes `cd backend` and `cd ../frontend`. The `uv run pytest -q` form was never recorded as run. |
| Style 1 "real prices" | Addressed | "reported wholesale prices". |
| Style 2 voice-first promise vs typed trade | Addressed | "speak or type"; trade row says typed. |
| Style 3 English "good" | Addressed | Replaced by "3 of 3 near-exact" on synthetic audio. |
| Style 4 planner range unexplained | Addressed | "two runs, native and Docker". |
| Style 5 "Works" without evidence | Partly | Rows say "Covered by backend tests" with no test ids. |
| Style 6 "synthetic round trips" jargon | Addressed | "Audio is produced. Nobody has listened." |
| Style 7 bare 65/100 | Addressed | Scale and follow-up given. |
| Style 8 first-start wording | Addressed | Same as Zoom-out F7. |
| Style #23 (Blocker, DEMO_SCRIPT) | Not applicable | Not the README. The script (lines 16 to 17) now matches the README's wording. |

Earlier Blocker or Major findings not addressed: 3 rows (Zoom-out F1, Design critic F3, Structural 1). They are one defect counted three times.

## 2. New findings

### N1. Major. Tests row cites numbers the cited source does not contain
- Evidence: README.md:43 ("116 backend tests pass", "passed in three runs", "In the last full 17-test run, 16 passed"). `docs/TEST_PLAN.md:269`: "Backend 114 passed", the rehearsal "passed 4 of 4 in two separate runs", and the full 17-test runs "failed once" with no pass count. No run-log row has 116. `docs/deck/deck.html:94` repeats 116 and "three times".
- Why it matters: README.md:28 sends readers to TEST_PLAN for "Commands and results". Product rule 5 limits claims to recorded evidence. 116 is probably 114 plus the two new tests, but no run is recorded.
- Fix: run `pytest` and the 17-test Playwright suite once on the final build, append one run-log row with the date, commit hash and counts, and copy those counts into README, deck and PDF. If no run is possible, write the recorded 114 and "two runs".

### N2. Major. "No human speaker has been tested in any language" contradicts the independent audit
- Evidence: README.md:31 against `docs/FINAL_QA_AUDIT.md:26` ("One controlled English microphone price lookup passed... Hindi and Telugu microphone price lookups failed") and lines 55 to 57 ("Human language" table with a failed Telugu run). README.md:64 itself reports that an outside tester got repeated text from the microphone. `docs/deck/deck.html:104` has the same sentence.
- Fix: write "No human speaker has validated any language on the current build. An independent tester used a microphone on an earlier build: English passed, Hindi and Telugu failed (`docs/FINAL_QA_AUDIT.md`)." Apply the same wording to the deck.

### N3. Major. The submitted state is not the described state
- Evidence: `git status` lists README.md, `backend/app/services/proposals.py`, `backend/app/models/manager.py`, `backend/app/api/app.py`, `backend/tests/test_audit_fixes.py`, `docker-compose.yml`, `.env.example`, deck and PDF as modified and uncommitted. HEAD is `2d2d89b`. The TEST_PLAN final row says "at the commit below" and names no commit. The Docker runs predate the cancel-by-voice and all-voices-download changes. README.md:42 claims a fresh-clone run without naming a commit.
- Fix: commit, rebuild the image, run the two-user script, the 17 browser tests and one cold start with the models volume emptied (this exercises the new all-voices download on a small VM), append one row naming the commit, and name that commit in README.md:42. Do not push the README before that row exists.

### N4. Nit. Dead cloud-key setting still in code
- Evidence: `backend/app/config.py:61` still reads `GEMINI_API_KEY`; nothing else uses it.
- Fix: delete the field.

### N5. Nit. Non-Docker run and Develop block remain unrecorded
- Evidence: README.md:96 uses `uv run pytest -q`, while TEST_PLAN rows use `.venv\Scripts\python.exe -m pytest tests -q`. The non-Docker paragraph does not name the setting that points the app at the llama server. No run-log row covers either.
- Fix: run both once and record, or label the section "not part of the recorded runs".

### N6. Nit. "Before Ready, price questions still get an answer" has no recorded run
- Evidence: README.md:21. Code path exists (`agent/loop.py:93-102`, `planner.py:147-168`, template `llm_down_rules`). TEST_PLAN records only the 25 s timeout fallback; I found no test or run for the not-ready start-up window.
- Fix: run a price question during warm-up and record it, or say "designed to".

### N7. Nit. Behaviours a judge can hit that the README omits
- Evidence: `api/app.py:149-151` rejects any host other than local or private names unless `PUBLIC_BASE_URL` is set (the README names only `APP_PORT`). Approval-card warnings in `ApprovalCard.tsx` are English-only (critic F6.7). Offers default quantity and price when none is spoken (`services/offers.py:77,81`).
- Fix: one line each under Known limits. These are not re-verified by me beyond the critic's citations, except the host check.

### N8. Nit. Disk figure and "first start" claims are still estimates
- Evidence: README.md:23 "about 8 GB free disk"; no `docker system df` result in TEST_PLAN. The download duration is not timed anywhere.
- Fix: measure and record, or write "at least 8 GB (estimate)".

### N9. Nit. Safety claim "No floating point" reads wider than the code
- Evidence: README.md:71 is about money and grams, which holds. `domain/matching.py:21-29` uses float division and `round()` for match score points (not money).
- Fix: "No floating point in stored or displayed money."

New findings: Blocker 0, Major 3 (N1 to N3), Nit 6 (N4 to N9).

## 3. Verdict

The README is not fit to submit yet, but it is close. Its structure, honesty about languages, limits, scope and safety design are now sound, and most earlier findings (first-start time, latency range, memory settings, audit verdict, definitions, privacy, unavailable-language behaviour) are fixed against the evidence. Cancel by voice and all-voice download are fixed in code and tests, though not yet run in Docker. Three things block it: the tests row (116, "three runs", "16 passed") that TEST_PLAN does not support, the "no human speaker in any language" sentence that the independent audit contradicts, and the fact that none of the revised files or the two code fixes are committed or covered by a recorded run. Fix those by running the suites once on the final build, recording one run-log row, committing, and correcting the two sentences (and the matching deck lines). The Nits can wait.
