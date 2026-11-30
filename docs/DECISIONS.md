# Architecture Decision Log

Authority: `.kiro/specs/voice-to-deal/design.md`. Each record: context, decision, alternatives, evidence, trade-offs, status. Evidence labels as in `MODEL_EVALUATION.md` (V verified, A assumption).

## ADR-001 Approvals are database pending actions, not LangGraph interrupts
- **Context:** Gated actions need an explicit user tap. The trade needs approvals from two users who act hours apart.
- **Decision:** Agent-proposed gated tool calls create `pending_actions` rows bound to an `args_hash` that includes the content hash of the referenced draft. A decision endpoint executes the stored arguments in the same transaction. The agent turn ends at the card. The counterparty's trade approval is not a pending action: it is a tap on the trade (`POST /api/trades/{id}/approve`) recorded in `trade_approvals(trade_id, user_id, terms_hash)`. (Revised after review: two mechanisms were collapsed into one pattern plus one direct tap.)
- **Alternatives:** (a) LangGraph `interrupt()` per approval. (b) Voice "yes".
- **Evidence:** LangGraph interrupt pauses a graph and resumes with `Command(resume=…)` [V docs]. A cross-user approval does not fit one user's graph, and a resumed node re-executes from its start, which complicates side effects (A, general LangGraph semantics, to confirm in S-06).
- **Trade-offs:** + durable, auditable, restart-safe, model-independent. − LangGraph's built-in HITL feature is unused.
- **Status:** accepted.

## ADR-002 `commit_trade` is a SYSTEM tool inside one SQLite transaction
- **Decision:** Only the approval service can call it, after recording the second approval, using `BEGIN IMMEDIATE`, conditional inventory `UPDATE`, unique constraints and state guards.
- **Alternatives:** Model-callable commit with validation; optimistic concurrency with retries.
- **Trade-offs:** + exactly-once by construction; the model cannot reach commit. − single writer (acceptable at demo scale).
- **Status:** accepted.

## ADR-003 LangGraph for the turn loop, with a plain-loop exit
- **Context:** The stack is frozen with LangGraph. The loop is five nodes with bounded iterations.
- **Decision:** Implement behind an `AgentRuntime` interface using LangGraph + `AsyncSqliteSaver`. Spike S-06 is time-boxed to 1 h. If it blocks, ship the same nodes as a plain async loop with checkpoint-less state in `app.db`.
- **Evidence:** langgraph 1.2.24 and langgraph-checkpoint-sqlite 3.1.3 exist on PyPI [V]; install on Python 3.11 not tested (A).
- **Trade-offs:** + keeps the approved stack. − extra dependency weight for a small graph. Honest note: a plain loop would be simpler.
- **Status:** accepted pending S-06.

## ADR-004 Money as integer paise per kg, quantity as integer grams
- **Alternatives:** `Decimal` columns; floats.
- **Why:** Agmarknet reports rupees per quintal; 1 quintal = 100 kg gives exact paise per kg for integer-rupee prices. Integers avoid driver and rounding issues; total = round-half-up(g × paise/kg ÷ 1000) once.
- **Status:** accepted.

## ADR-005 Deterministic templates render every number, party and status
- **Context:** Qwen3-1.7B quality in Telugu/Hindi is unverified (A). The TTS models do not convert currency or decimals [V Telugu card].
- **Decision:** Replies come from localized templates filled with stored values. LLM prose is optional, digit-stripped, and off by default.
- **Alternatives:** Free LLM generation in the user's language.
- **Trade-offs:** + accurate confirmations, testable round trip. − less fluent, needs native-speaker review of catalogs; flagged as a requirement (R-LANG-02.6). It does not violate "no scripted agent responses" because templates render real tool results; the rule R-ZMD-03.2 forbids canned replies keyed to the demo scenario.
- **Status:** accepted.

## ADR-006 Model downloads are done by `app`, the GGUF included
- **Decision:** `app` downloads pinned, SHA-256-verified files to a shared volume; `llm` waits for a `.ok` marker and mounts the volume read-only.
- **Alternatives:** `llama-server -hf …` downloads by itself (no checksum, no progress for the UI).
- **Evidence:** Anonymous pinned downloads answer 200 [V]. `/bin/sh` in the llama.cpp image is **A** (S-05).
- **Fallback:** `llm` downloads with `--model-url` and the readiness bar shows "LLM starting" without progress.
- **Status:** accepted pending S-05.

## ADR-007 Market data chain and bundled snapshot
- **Decision:** official (key) → keyless mirror → cache → dated snapshot → unavailable. Snapshot is created by script from real responses and labelled historical.
- **Alternatives:** official API only (key required, violates keyless rule); hand-copied sample prices (violates zero mock data).
- **Evidence:** keyless mirror works [V 2026-11-29, one observation]; keeps 30 days only, so the snapshot must be built before submission.
- **Risk:** single hobbyist-run mirror; mitigated by cache and snapshot.
- **Status:** accepted.

## ADR-008 Batch ASR via REST upload, not streaming
- **Decision:** `MediaRecorder` blob → `POST /api/voice/transcribe`.
- **Alternatives:** WebSocket streaming ASR; browser Web Speech API (sends audio to a cloud service, inconsistent Indic support).
- **Trade-offs:** + simple, works with faster-whisper. − latency equals utterance length + processing.
- **Status:** accepted.

## ADR-009 TTS via ONNX Runtime, eSpeak NG for Urdu
- **Evidence:** ONNX path needs no PyTorch [V]; Urdu model absent from collection [V]; eSpeak NG lists `ur` [V].
- **Risks (A):** package module-name collision; non-Telugu number handling; eSpeak Urdu quality.
- **Status:** accepted pending S-04.

## ADR-010 Polling over SSE
- **Decision:** `/api/readiness` every 3 s while not ready; `/api/inbox` every 10 s. No SSE/WebSocket in P0.
- **Trade-offs:** + less code and failure modes. − delay up to 10 s for incoming offers. Revisit if the demo needs live updates.
- **Status:** accepted.

## ADR-011 Authentication
- **Decision:** handle + password (≥ 8 chars), Argon2id, opaque server-side sessions, CSRF header, lockout. No OTP, email or phone.
- **Alternatives:** PIN only (weak); OTP/SMS (needs a provider and PII).
- **Trade-offs:** Typing a password is hard for low-literacy users; a family member or helper may need to set it up. Acknowledged limitation.
- **Status:** accepted.

## ADR-012 Approvals only by authenticated tap
- **Decision:** Voice can request and explain; only a tap approves. Optional voice-confirm is out of P0.
- **Why:** ASR errors and replay make voice a weak consent signal; the brief says voice confirmation is not biometric authentication.
- **Status:** accepted.

## ADR-013 Language status is evidence-driven
- **Decision:** `language_status.json` changes only after a recorded evaluation (R-LANG-02). The UI and docs read this file.
- **Status:** accepted.

## ADR-014 Additions to the 17 tools
- **Decision:** add `publish_requirement` (symmetry with `publish_listing`) and `close_posting` (P1). Keep the 17 names unchanged.
- **Status:** accepted.

## ADR-015 No reservation of stock by offers
- **Decision:** inventory is checked at offer, at trade preparation and at commit; only commit decrements.
- **Alternatives:** reserve on prepare (griefing risk, expiry bookkeeping).
- **Trade-offs:** a trade can fail at commit if stock sold elsewhere; handled by `INVENTORY_UNAVAILABLE`.
- **Status:** accepted.

## ADR-016 Planner extracts, state machine constrains
- **Decision:** The LLM returns intent, slots and one action; `StateGuard` lists legal actions per workflow state. Numbers need grounding in transcript or stored values.
- **Why:** Small models choose reliably from short lists; numbers are the highest-risk output.
- **Status:** accepted pending S-01.

## ADR-017 Reviews in Kiro
- **Decision:** Goldfish-style reviews use Kiro sub-agents with persona files fetched from the EGM repo, because the EGM plugin is not installed for Kiro and Kiro is not in EGM's supported-harness list. See `docs/reviews/EGM_REVIEW.md` for limits.
- **Status:** accepted.

## ADR-018 Trade terms are immutable; a counter cancels the pending trade
- **Context:** The first draft had `terms_version` and "approvals reset", but no operation could change terms after `prepare_trade` (offer `ACCEPTED` was terminal). Two reviewers found it independently.
- **Decision:** Terms never change. A counteroffer by the recipient on an offer with a pending trade cancels that trade (`TERMS_CHANGED`) atomically and creates the new open offer. Reject, cancel or expiry returns the offer to `OPEN` if unexpired. The terms hash excludes the trade id so the preparer's card matches what is stored.
- **Alternatives:** Versioned terms with approval resets (more state, resettable-approval griefing).
- **Status:** accepted.

## ADR-019 Free text never reaches the model
- **Decision:** ModelViews expose ids, enums, numbers, dates and charset-checked canonical names only. Display names, handles, varieties, notes and market strings are shown in the UI but not given to the model. Commodity and place resolution are deterministic.
- **Why:** The first draft allowed seller names and `variety` into context (reviewer finding). Structural exclusion beats filtering.
- **Status:** accepted.

## ADR-020 Scope tiers superseded by vertical slices
- **Decision:** The v1.3 task plan no longer treats Core/MSS/Target as release tiers. It uses S0, V1 visitor voice market discovery, V2 sell, V3 negotiate, V4 bilateral trade/contact/history, and V5 proof/package. Voice is the first release gate and is never deferred behind backend breadth.
- **Retained/deferred:** all 17 named tool contracts remain in the authoritative requirements/design, but are implemented slice by slice; requirement-side matching, additional languages, optional Gemini and public deployment remain later work. Neural TTS is P0 for the candidate validated language and P1 for the rest.
- **Status:** supersedes the v1.1 ADR-020 text.

## ADR-021 Implementation deviations from the frozen design (2026-11-29/30)
- **Plain async loop instead of LangGraph** (the ADR-003 fallback was taken). One loop in `agent/loop.py`; no checkpoint database. Conversation state is a JSON column on `conversations`.
- **No SQLite FTS5.** Commodity and place resolution use lexicons plus `difflib`. The catalogue is small, so full-text search added nothing.
- **Action-only model output.** The LLM returns `{goal, action}` under a JSON-schema enum limited to the actions StateGuard allows. Code builds every argument from role-tagged number mentions, slots and database rows, so numbers are grounded by construction. A 1.7B model was unreliable at writing arguments, and the first design let it write numbers. Replaces the argument-writing flow in ADR-016.
- **Rules fallback** (`rules_choose`) answers price questions when the LLM is down.
- **`cache_prompt` is true** for planner calls (design said false): the few-shot prefix is static and caching cut latency.
- **Server warm-up.** At startup the app runs one planner call, one ASR decode and one synthesis per voice, so the first user request does not pay start-up cost. A cold first price question measured 4.0 s after this change (28-58 s before).
- **Model manager** (`models/manager.py`, `models.lock.json`): anonymous pinned downloads, resume, three retries, per-file SHA-256 or git-blob hash. The `llm` container waits for the `.ok` marker.
- **Native development on Windows.** llama.cpp b12845 was used natively for the spikes; the compose file uses the pinned GHCR image `server-v1.1.0`.
- **Status:** accepted.
## ADR-022 Larger speech model for Hindi and Telugu (2026-11-30)
- **Decision:** `ASR_ROUTES=hi=turbo,te=turbo`. English stays on Whisper small. If the larger model is not on disk, the small one answers and the transcript quality guard rejects looping output.
- **Why:** an independent audit got unusable Hindi and Telugu text from the microphone. On synthetic speech, small returned looping garbage for Telugu and wrong words for Hindi, and turbo returned usable text (MODEL_EVALUATION S-02).
- **Cost:** +1.6 GB download, about +1.3 GB RAM when loaded, about 21-29 s per clip on the dev CPU with memory to spare, about 60 s inside a 3.76 GiB Docker VM. The UI says so while it waits.
- **Memory handling (found by running it):** loading the large model inside the web process killed the app container in a 3.76 GiB VM, and kept the language model thrashing afterwards. On a machine under 6 GB the large model now runs in a one-shot worker process (`voice/asr_worker.py`) and is not started when less than 1,700 MB is available. The small recognizer and non-English voices load on demand.
- **Not decided by this evidence:** accuracy on real speakers. Hindi and Telugu remain `experimental`.
- **Status:** accepted.

## ADR-023 Compact planner answer and batch threads (2026-11-30)
- **Decision:** the planner asks llama-server for "<goal> <action>" through a GBNF grammar of the allowed words, instead of a JSON object through a JSON schema. The few-shot examples use the same form. llama-server also gets `-tb 8` (threads for prompt reading).
- **Why:** on the dev CPU every answer token costs about 0.2 s, and the JSON form spends 10 of its 15 tokens on forced braces, quotes and key names. Measured median per call: 9.43 s before, 5.10 s after (MODEL_EVALUATION section 8). The closed word list, the StateGuard list and the validator are unchanged, so the model can still only pick an allowed action.
- **Rejected:** flash attention on CPU (`-fa on`), because prompt warm-up doubled; skipping the model for more turn types, because the model should keep choosing the step.
- **Status:** accepted.
- **Follow-up (same day):** thread counts are no longer fixed at 4 and 8. The llm container uses `nproc`: half of the CPUs (rounded up) for answers, all of them for prompt reading. The recognizer uses half of the CPUs the app process may use. `LLM_THREADS`, `LLM_BATCH_THREADS` and `ASR_CPU_THREADS` override this. This was checked on the dev VM (8 CPUs: 4 and 8 threads, as measured); other machines are unmeasured.

## ADR-024 Direct price path (2026-11-30)
- **Context:** a clear, standalone price question with a known crop (for example "tomato price in Hyderabad") always ended in the read-only `get_market_prices` call, but waited 5 to 12 s for the model to say so.
- **Decision:** the agent loop (`agent/loop.py`, `direct_price`) sends such a turn straight to `get_market_prices`. The step is recorded with planner `direct`, and Talk labels it "Direct price lookup". Every other turn, and any price question with a quantity, price or follow-up, still goes to the model.
- **Why:** measured median for that turn type went from about 7.5 s to 0.93 s through the API on the dev machine. The tool is read-only and has no approval, so skipping the model does not weaken any safety rule.
- **Trade-off:** the visitor price flow and the demo price question no longer show model routing. R-LANG-04.1 asks for "model-chosen tool" in the end-to-end voice check; that was met on earlier builds (TEST_PLAN, English voice rows) but not re-run on the final build with a phrase that reaches the model.
- **Status:** accepted. ADR-021's planner output bullet is superseded by ADR-023.
## Change log
| Date | Change | Reason |
|---|---|---|
| 2026-11-29 | Initial ADRs | specification phase |
| 2026-11-29 | ADR-001 revised; ADR-018..020 added | Goldfish review findings |
| 2026-11-30 | ADR-021 implementation deviations | implementation reality |
| 2026-11-30 | ADR-022 larger ASR for hi/te | acceptance audit and synthetic comparison |
| 2026-11-30 | ADR-023 compact planner answer, -tb 8 | measured planner latency |
| 2026-11-30 | ADR-024 direct price path | final EGM review (M6) |
