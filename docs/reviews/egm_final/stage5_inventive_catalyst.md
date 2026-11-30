# Stage 5 Inventive Catalyst review of README.md

Reviewer: Inventive Catalyst Goldfish, Mode REVIEW. Read-only. Nothing was run. The product rules (humans decide, no mock data, honest claims) and the frozen two-container architecture are treated as fixed invariants, not as contradictions.

Scope note: most of this product already resolves its contradictions well. Examples are the narrowed-action planner with a rules fallback (Beforehand Cushioning), the ASR worker released after each recording (Cheap Dispensables), the single warm-up thread chain (Preliminary Action), and the provider chain of live data, cache, snapshot, then "unavailable". Those are not listed below. The findings are the places where a trade-off is still presented as unavoidable.

## Finding 1
1. **Severity**: Major
2. **Affected scope**: README "What works" row 2 and "Known limits", Speed on a CPU laptop. Evidence: README.md lines 32 and 56; `backend/app/agent/loop.py` lines 93-102; `backend/app/agent/planner.py` line 111 (25 s timeout); `docs/FINAL_QA_AUDIT.md` follow-up table (23.152 s model step, result at 27.1 s), MV-05.
3. **False compromise**: The flagship first action, a price lookup, always waits for the 1.7B model to pick `get_market_prices`. The README states "roughly 4 to 15 s", but an independent run measured 23 s for the model step and a first microphone turn took far longer. The text treats model latency as a fixed cost of "the model chooses the next tool". For a bare price question the planner has one sensible action, and the tool itself takes 2 to 64 ms.
4. **Proposed resolution**: Use Segmentation by confidence. When the existing rules classifier finds exactly one commodity and a price intent, and `allowed` has a single read-only action, run `get_market_prices` immediately. Mark the trace `planner: rules-fast`. Keep the model for ambiguous and write-adjacent turns. The validator and approval gates are unchanged. Fallback routing already exists in `rules_choose`, so this is a small change. If it cannot be done before the deadline, disclose instead. Change README line 32 to say "for read-only price questions the model's choice is confirmed by the code; the model step takes 4 to 23 s on a 4-core CPU", and keep the range from the audit rather than the best case.
5. **Secondary liabilities**: This weakens the claim "the model chooses the tool" for simple price questions, so README, deck and demo script wording must change with it. It adds a second path to test. The rules path has a known mis-route bug (MV-03, seller versus buyer), so the fast path must be limited to price-only phrases. Do not apply it after a pending draft.

## Finding 2
1. **Severity**: Major
2. **Affected scope**: README "Languages" (Hindi, Telugu rows) and "Needs". Evidence: README.md lines 10, 42-43; `docs/MODEL_EVALUATION.md` S-02 row (turbo 21-29 s per clip regardless of length; the encoder reads a fixed 30 s window); `backend/app/config.py` line 58.
3. **False compromise**: Accuracy is traded against latency as if it were a law. Hindi and Telugu use the large model and take about 20 s on 6 GB or more, and about a minute on 4 GB. Only synthetic audio supports the accuracy claim. The default Docker Desktop VM on the 8 GB dev machine is 3.8 GB, so the default experience for those two languages is a minute. This is also the machine that will probably record the demo.
4. **Proposed resolution**: Before the deadline, treat it as disclosure plus configuration. Put the minute-long figure in the first table row for those languages rather than in the cell's tail. Add one README line telling users to raise the Docker memory limit to 6 GB, with the exact setting. The demo script already keeps those languages typed, so no change is needed there. After the hackathon, use Dynamics: choose the model by clip length and memory, run small first and fall back to the larger model only when the quality guard rejects the text. The guard exists already (looping text is rejected). This avoids the 20 to 60 s cost on clips the small model handles.
5. **Secondary liabilities**: The cascade doubles worst-case latency for the clips that fail. Hindi and Telugu quality thresholds would need tuning with real speakers, which has not happened.

## Finding 3
1. **Severity**: Major
2. **Affected scope**: README "Known limits", First start. Evidence: README.md lines 9, 53; `backend/app/api/app.py` lines 42-98 (warm-up chain, 400-420 s waits); `docs/DEMO_SCRIPT.md` before-recording step 1; `docs/FINAL_QA_AUDIT.md` follow-up (about 4.5 minutes with models already present).
3. **False compromise**: The first-start cost (3.6 GB download, then about two minutes of prompt evaluation, with a measured readiness near 4.5 minutes even with the models in the volume) is presented as a limit. Meanwhile the submission requirement is "docker compose up from a fresh clone". A judge who waits several minutes with a "preparing" status may decide it is broken. The prompt-prefix evaluation is deterministic, so it is repeated on every container start.
4. **Proposed resolution**: Pre-deadline and cheap: state a concrete expectation near the top of "Run it", for example "Allow about 5 minutes after models are downloaded and longer on the first download. Open the page: it shows progress." Pre-deadline, check that the app status line says what it is waiting for. Post-hackathon, apply Preliminary Action: save the llama.cpp slot state for the static few-shot prefix to the model volume (`--slot-save-path`, restored on start). Warm-up then becomes a file load.
5. **Secondary liabilities**: The saved state is tied to the exact model, context size and llama.cpp build, so it must be invalidated whenever the lock file changes. It adds a file in the volume and a restore failure path. It is not suitable for the last hours before the deadline.

## Finding 4
1. **Severity**: Major
2. **Affected scope**: README "What works" table rows 3 and 7, and "Known limits", Independent audit bullet. Evidence: README.md lines 34, 38, 61; `docs/FINAL_QA_AUDIT.md` follow-up header ("CONDITIONAL GO for an English-voice demo", "full suites were not rerun in this follow-up"); `docs/TEST_PLAN.md` was not checked line by line.
3. **False compromise**: The README trades honest provenance for a clean summary. The "Tests recorded on 2026-11-30" row and the "Works" cells read as one verified level. The independent audit verified only an English microphone price lookup on the earlier build, plus spot checks of layout and pricing on the rebuild. It did not rerun the 112 and 13 suites, and it saw no human Hindi or Telugu speech. The line "an outside tester scored the earlier build 65/100" gives the older score and not the later verdict.
4. **Proposed resolution**: Apply Self-Service to the claims: add a third column, "Independently checked", to the capability table, with values such as "yes, English mic, earlier build", "team-run only" and "not tested". Add the audit's later "conditional go" conclusion next to the 65/100 score. This takes minutes and is only a disclosure change.
5. **Secondary liabilities**: A visible "team-run only" label may lower first impressions. It protects the "honest claims" rule, which the product steering names as non-negotiable.

## Finding 5
1. **Severity**: Nit
2. **Affected scope**: README "Safety design" first bullet and "What works" row 2. Evidence: README.md lines 32, 66; `backend/app/agent/planner.py` line 116 (`max_tokens` 40); `docs/deck/deck.html` line 137 (fallback after 25 s).
3. **False compromise**: The README accepts that the rules fallback has to say so when the model is slow. The audit found fallback copy that claimed "a simple price lookup" after a successful seller search (MV-05) and a fallback that routed buy requests to a seller listing (MV-03). Correctness is traded for continuity in the one path that is least tested. The README does not mention this.
4. **Proposed resolution**: Add Blessing in Disguise: when the planner times out, show the bounded rules result only if the rules path and the user's phrase agree on a read-only action. For write intents, return "the model is busy, try again" instead of a rules-drafted listing. Whether this has been done is not visible in the README. If it has, record it. If not, make it a one-line disclosure under "Known limits". Writes still need approval taps either way.
5. **Secondary liabilities**: Users on a slow CPU see more "try again" messages for write tasks. Retry guidance has to be localised in three languages.

## Finding 6
1. **Severity**: Nit
2. **Affected scope**: README "Speed on a CPU laptop" and deck, demo timing. Evidence: README.md line 56; `docs/DEMO_SCRIPT.md` 0:10-0:50 row ("planner 4 to 12 s, whole answer 14 to 24 s"); `docs/deck/deck.html` line 137 (23 s retest, 55 to 75 s cold cache); `docs/FINAL_QA_AUDIT.md` follow-up (27.1 s).
3. **False compromise**: The demo script takes the rehearsal range as the expected experience and edits out waits with captions. The audit measured 27.1 s end to end for a typed price question on the rebuild. A judge reproducing the demo on similar hardware may see a gap against the video. The README range (4 to 15 s) is narrower than the deck's own evidence (up to 23 s, 55 to 75 s cold).
4. **Proposed resolution**: Do before the deadline: make the README range match the deck (add the 23 s retest and the cold-cache figure), and add to the video caption the actual waiting time that was removed. Applying Finding 1 would remove the problem for the demo's first scene.
5. **Secondary liabilities**: A wider range looks slower. It is still the number the product measured.

## Finding 7
1. **Severity**: Nit
2. **Affected scope**: README "Needs" and "Known limits", Memory. Evidence: README.md lines 10 and 55; `docker-compose.yml` line 12 (`-c 4096 -np 1 -t ${LLM_THREADS:-4}`); `backend/app/config.py` lines 22 and 37 (6 GB threshold switches ASR routes).
3. **False compromise**: Three behaviours change below 6 GB (ASR worker per recording, English-only voice at start, refusal to start the large model). They are described as consequences of the host. The user has no single place to see which mode the app is in.
4. **Proposed resolution**: Expose the chosen mode in the existing status line, for example "low-memory mode: Hindi and Telugu recordings take about a minute". This takes one string from `config.constrained_memory()`. It does not change the architecture. Post-hackathon, fold the three settings into one documented profile.
5. **Secondary liabilities**: One more status string to translate, and it could alarm users on the default Docker setting. That is still the honest state.

## Items checked and not flagged
- Two-container architecture and the "no GPU, no key" constraint: invariants.
- Approval-before-commit and terms hash: invariants, not compromises.
- Publishing the language status as "experimental" for all languages: correct, and no cheaper path to "verified" exists without human speakers. That is a post-hackathon task.

## Counts
Blocker: 0. Major: 4. Nit: 3.
