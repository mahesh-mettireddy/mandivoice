# Stage 7 structural review: README.md

Reviewer: Structural Goldfish. Mode: REVIEW. Target: README.md, whole file.
Standard: feature-spec-standard.md, applied as far as it fits a submission front page. A README does not need an Alternatives section. Problem statement, goals and limits are covered below.
Read-only review. Nothing was run.

## Heading map

H1 MandiVoice. H2 sections in order: Run it (7), What works (21), Languages (36), Known limits (49), Safety design (57), No mock data (67), Develop (71), Try it alone (85), Demo and deck (89), Specs and docs (94), Credits and data (99). There are no skipped levels, no H3s, and the tables and code fences are well formed. Hierarchy and formatting pass.

## Findings

### 1. Major. Test counts disagree with TEST_PLAN.md

- Scope: README.md:34 ("112 backend tests and 13 single-worker browser tests"). The same claim is in deck.html:94.
- Evidence: the last row of the TEST_PLAN.md run log (line 269, "Final submission pass") records 114 backend tests passed and a 17-test browser suite. The 13-test row (line 264, and line 268 for the one-worker run) is older.
- The latest row also says the voice test failed once on a 120 s timeout in a full 17-test run, and that one English microphone run hit "No connection to the server". README:34 says only "13 single-worker browser tests". A judge who reads TEST_PLAN.md will find different numbers.
- Fix: quote the final row in the README, "114 backend tests; 17 browser tests, with the voice test passing alone and timing out once in a full run", and make the deck match. Or state that 112 and 13 are the earlier run and link the line. Do not leave the README and deck on numbers that the plan has superseded.

### 2. Major. Download size: README says 3.6 GB, HACKATHON_COMPLIANCE.md says about 2 GB

- Scope: README.md:15 and docker-compose.yml:2 say about 3.6 GB. HACKATHON_COMPLIANCE.md:47 says "≈ 2.0 GB model files … 'about 2 GB of models (estimate)'".
- Rationale: the compliance claims register is the document that fixes the wording of claims, and it conflicts with the README. The README figure is probably the newer one, since it includes Whisper large-v3-turbo. The register was not updated.
- Fix: update the compliance row to the measured total, or mark it stale. Keep the README figure only if it is measured and recorded in the run log.

### 3. Major. First-start expectations are split across three places and the README gives no wait time at the point of use

- Scope: README.md:7-19 ("Run it") against README.md:51 (Known limits), DEMO_SCRIPT.md:4 and TEST_PLAN.md:261.
- Evidence: the Run it section says "Open http://localhost:8000" right after `docker compose up`. A judge who does this sees a not-ready app. TEST_PLAN.md:261 records a cold start to "ready" of about 4.5 min with models already in the volume. A first start also includes a 3.6 GB download. DEMO_SCRIPT.md:4 says to wait for "Ready · Tap and speak" and then wait one more minute. The README mentions the roughly two-minute prompt read only in "Known limits", far from the run instructions.
- README.md:15 says "Price questions work as soon as the language model is ready". README.md:51 says price questions work through simple rules while the model is "preparing". These two statements disagree.
- Fix: add three lines to "Run it": (a) wait until the line above the microphone reads "Ready · Tap and speak", (b) the expected first-start time (download time is unmeasured, so say "depends on your connection"; model warm-up is about 4.5 min on the dev machine), (c) price questions work by rules before that. Delete the contradictory sentence at line 15.

### 4. Major. The README lacks a short problem and goals framing and a judge-oriented quick path

- Scope: README.md:1-5 and the order of sections.
- Rationale: the opening paragraph is a good problem statement. The section order then goes Run, What works, Languages, Known limits, Safety, Develop, Try it alone, Demo. The two things a judge needs after `docker compose up` are "Try it alone" (a two-window recipe, lines 85-87, with no link to the demo script's steps) and "Demo and deck" (lines 89-92). Both sit near the bottom, after Safety and Develop. The sole instruction for trying the product is one sentence: "Register two users and follow the deal flow." It does not say what the deal flow is, and the README never links to the DEMO_SCRIPT.md rehearsal text.
- There is no Non-goals line in one place. "No payment, logistics or legal contract" appears only as the last bullet of Safety design (line 65).
- Fix: move "Try it alone" and "Demo and deck" directly after "Run it". Make "Try it alone" a numbered list of 5 to 6 steps copied from DEMO_SCRIPT.md (price by voice, Telugu seller listing, Hindi buyer offer, accept, both approve, receipt). Add a one-line "Not included: payments, logistics, contracts, notifications, KYC" after the intro.

### 5. Major. The run instructions leave out the port override, the data reset, and the model-volume behaviour

- Scope: README.md:7-19 against docker-compose.yml:21 and :31-33, and .env.example:2.
- Evidence: the compose file maps `${APP_PORT:-8000}:8000`. The README hardcodes http://localhost:8000 and says only "Optional settings are listed in `.env.example`". If port 8000 is busy on a judge's machine the app fails to start, and the README does not name `APP_PORT` as the fix. The README also does not explain the two named volumes (`models`, `mandi-data`) or how to reset them. DEMO_SCRIPT.md:5 documents the reset, and a judge who wants an empty marketplace for the demo needs it (`docker compose down -v` also removes the models volume, so the script's partial removal matters).
- Fix: add "If port 8000 is busy, set `APP_PORT=8081` in `.env`." Add a two-line reset note: remove only the `<project>_mandi-data` volume to clear users and listings, and keep `models` to avoid the re-download.

### 6. Major. "Develop" section has an undeclared prerequisite chain and one unverified command

- Scope: README.md:71-83.
- Evidence: `cd backend && uv sync && uv run pytest -q` and `uv run ruff check . && uv run mypy app/domain app/tools --strict` are fine from `backend/`. The third block then runs `cd ../frontend`, which only works if the second command ran in the same shell without a `cd`. This is a fragile block. The TEST_PLAN.md run log invokes pytest as `.venv\Scripts\python.exe -m pytest tests -q`, not `uv run pytest -q`. The README does not say that `uv`, Node and Python 3.11 are required.
- README.md:79 gives a non-Docker run recipe (`uvicorn app.api.app:app`). `backend/app/api/app.py` exists, but no run-log row shows this path was run. The product rules say to claim only what was run.
- Fix: split into separate fenced blocks per directory, each starting with its own `cd`. List prerequisites (uv, Python 3.11, Node) in one line. Mark the non-Docker path "not part of the recorded runs" or record a run.

### 7. Nit. Duplicated content between "What works", "Languages" and "Known limits"

- Scope: README.md:41-47 (the Hindi and Telugu rows), README.md:17 (Needs), README.md:52-55 (Known limits).
- Evidence: "about 20 s with 6 GB or more, about a minute with 4 GB" appears at line 17 and twice in the Languages table (lines 41 and 42). The 4 GB / 6 GB memory behaviour appears at line 17 and again at line 52. The independent-tester small-model failure appears in the Languages rows and again at line 54.
- Fix: keep the timing and memory text in one place (Known limits) and link to it from the table. Keep each Languages row to status plus one note.

### 8. Nit. Model count inconsistent with the run log

- Scope: README.md:15 lists Qwen3-1.7B, Whisper small, Whisper large-v3-turbo and three voices, which is six items. TEST_PLAN.md:258 says "all 5 models". `.models` in the workspace holds six assets (llm, asr small, asr turbo, three TTS voices).
- Fix: say "six model downloads" in the README or correct the run log to say that the five-model run predates the turbo addition.

### 9. Nit. A few claims have no pointer to the evidence line

- Scope: README.md:29 ("Ran end to end with the real model, in Telugu and Hindi, text input"), README.md:33 ("Docker Compose from a fresh clone") and README.md:30 ("covered by tests").
- Evidence: the evidence exists (TEST_PLAN.md:256, 258 and 265), but the README gives a document name only. It does not name the commands or row dates.
- Fix: add "(TEST_PLAN.md, run log, 2026-11-30)" per row, or one sentence that points at section 4 of TEST_PLAN.md ("Run log").

### 10. Nit. "Demo and deck" links point to plain code spans, not Markdown links

- Scope: README.md:91-92, 95-96, 101.
- Evidence: paths are in backticks, so they are not clickable on GitHub. The standard expects links to follow a consistent pattern. The README mixes backtick paths (`docs/...`) with one bare URL at line 9.
- Fix: use `[text](relative/path)` for docs, the deck PDF and `THIRD_PARTY_NOTICES.md`. Add a link to `docs/deck/deck.html` if it is meant to be viewed. Make the repository URL a link in the intro.

### 11. Nit. Section ordering and naming

- Scope: README.md:49 ("Known limits (2026-11-30)"), README.md:36 ("Languages (honest status)"), README.md:85 ("Try it alone").
- Evidence: Known limits sits between the capability tables and Safety, while the run-time limits (memory, first start) belong next to "Run it". "Try it alone" is unclear to a fresh reader ("alone" in what sense). "honest status" is editorial.
- Fix: rename to "Try the deal flow yourself" and "Language status". Place Known limits last before Credits, with a one-line pointer from "Run it".

## Checks that passed

- Compose services, environment variables and defaults in docker-compose.yml match `.env.example` (APP_PORT, PUBLIC_BASE_URL, TTS_PRELOAD, ASR_MODEL, ASR_ROUTES, ASR_UNLOAD_AFTER_USE, LLM_THREADS, GEMINI_API_KEY). `ASR_ROUTES=` (empty) in `.env` works as described, because the compose default uses `-` and not `:-`. The README's "no API key, no .env" claim holds.
- The `llm` service has no published port, which matches "Port 8080 not published" in the run log.
- Files the README references exist: LICENSE, THIRD_PARTY_NOTICES.md, docs/MODEL_EVALUATION.md, docs/DEMO_SCRIPT.md, docs/deck/MandiVoice_pitch_deck.pdf, the review documents, scripts/make_fake_mic.py, build_lock.py, eval_planner.py and build_snapshot.py.
- The planner numbers (29 and 30 right actions, 32 and 33 right goals, 35 held-out phrases) match TEST_PLAN.md:263.
- The ACCEPTANCE_AUDIT score (65/100) matches HACKATHON_COMPLIANCE.md:3.
- The demo timings in DEMO_SCRIPT.md (planner 4 to 12 s) fit the README's "4 to 15 s" range.

## Count

Blocker 0, Major 5, Nit 6.
