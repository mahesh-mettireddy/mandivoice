# MandiVoice — Voice-to-Deal: Implementation Plan

**Status:** v1.3 — vertical slices after the owner's ten corrections, revised after the final fresh-context review (`docs/reviews/EGM_REVIEW.md` §5). Implementation starts when the owner replies "go" to `docs/READINESS_REPORT.md` §8.
**Authority:** `requirements.md` (what), `design.md` (how). Test cases are in `docs/TEST_PLAN.md`.
**Estimates are planning guesses, not measurements.** Hours are effort for one engineer working with Kiro.
**Fixed facts:** deadline 2026-11-30 23:59 IST (confirmed by organizer emails); public repo `https://github.com/mahesh-mettireddy/mandivoice` exists (public, empty on 2026-11-29); licence Apache-2.0.

## 0. How to use this plan

- Task id = `TASK-<phase>.<n>`; spikes `TASK-S-<nn>`. Tick a box only when every acceptance criterion and every listed test passes. The detailed task bodies are in the catalog below (§ Catalog); **execution order is the slice order in §0.2, not the catalog order.**
- **Definition of done (every task):** listed tests pass; `make check` (ruff, mypy strict on `domain/` and `tools/`, tsc, import-lint, SQL scan) passes; no mock or fabricated commercial data in application code; new user-visible claims added to the claims register in `docs/HACKATHON_COMPLIANCE.md`; commit referencing the task id pushed to the public repo.
- **Principle:** voice-first is the product. Every slice adds backend, agent, voice and UI together and ends in a demo that a person can run with `docker compose up`. We never build "all backend first". REST cards remain a fallback and accessibility path, not a replacement for the voice agent.
- Tier tags in the catalog (`[Core]`, `[MSS]`, `[Target]`) from v1.1 are retired; use the slice assignment.

## 0.1 Capacity versus load (honest arithmetic, recomputed after the final review)

Clock: the review ran at about 21:10 IST on 2026-11-29. The deadline is 23:59 IST on 2026-11-30, so about 26.8 h remain; reserving 1 h spare leaves about 25.7 h. Productive effort is about 70 % of that per session (about 18 h); **two parallel Kiro sessions give about 36 h of effort**. All hours below are planning estimates.

| Slice | Contents (task ids, hours) | Effort |
|---|---|---|
| S0 Foundations | 0.1 (1.0), 0.2 (1.25), S-05 (1.0), S-02 (1.0), S-01 (1.0), S-04 (1.0), S-03 (0.5, incl. interim snapshot), S-07 (0.25), S-06 (0.5) | 7.5 h |
| V1 Ask the market by voice (visitor) | 1.1 (1.0), 1.11 (0.5), 1.2-price/unit part (0.5), 1.3-visitor part (0.75), 1.4 (3.0), 1.12a (0.75), 1.13 (1.0), 2.1 (2.0), 2.2 (2.0), 2.3 (2.0), 2.4 (1.5), 2.5a (1.75), 2.6 (1.5), 3.1 (1.5), 3.2 (1.5), 3.3 (1.0), 3.4 (1.0), 4.1 (1.5), 4.3 (2.0), 4.4 (1.0), 4.9 (0.5) | 28.25 h |
| V2 Sell by voice | 1.3-rest (1.25), 4.2 (0.75), 1.8 (1.5), 1.5 (1.5), 1.12b (0.75), 2.5b (1.25), 4.5-listing cards (1.0), 4.6a approval card (1.0) | 9.0 h |
| V3 Buy and negotiate by voice | 1.6 (1.0), 1.7 (1.5), 2.9-V3 (0.75), 4.5-match cards (0.5), 4.6b inbox and timeline (1.25) | 5.0 h |
| V4 Bilateral trade, contact, receipt, history | 1.9 (3.0, incl. consent snapshot), 1.10 (0.75), 2.9-V4 (0.75), 4.6c trade card with consent (0.75), 4.8 (1.0) | 6.25 h |
| V5 Prove and package | 2.7 (0.5), 4.11 (0.75), 5.1 (1.5), 5.3 (1.5), 5.2 (1.0), 5.4 (0.5), 5.5 (0.5), 5.6 (1.0), 5.7 (2.5) | 9.75 h |
| **Total** | | **65.75 h** |

**Load is about 1.8 times capacity (65.75 h against about 36 h).** Submission essentials that can never be cut (5.2 fresh-clone test, 5.3 voice validation, 5.6 README and notices, 5.7 video and deck) take about 6.5 h, leaving about 29.5 h for S0 and the feature slices. S0 + V1 alone are 35.75 h, so **even the first slice does not fit at these estimates**. Two responses are built into the plan: (1) V1 is trimmed in the order below before work starts if S0 shows the estimates are right; (2) the owner is told now that, at these estimates, the realistic shipped scope is the validated visitor voice-first market agent (V1), possibly with part of V2. Anything later is reached only if Kiro-assisted throughput is clearly better than these estimates, which Gate V1 will reveal.

### Time plan and gates (H = hours from 21:15 IST on 2026-11-29; deadline ≈ H26.7; submit by ≈ H25.7)

| Block | Slice | Gate |
|---|---|---|
| H0 – H3 | S0 | **Gate A:** record spike results in `docs/MODEL_EVALUATION.md` §4; choose the validated candidate language by the numeric rule below; fix `-c`/`-np`, schema shape, TTS module approach, compose handshake |
| H3 – H15 | V1 | **Gate V1:** `docker compose up`; a visitor speaks a price question in the candidate language and gets a market card with provenance, a spoken reply and a trace of the real tool call, with the visitor injection subset passing (TC-E2E-06). Measured V1 progress at H9 decides whether V2 is attempted |
| H15 – H19 | V2 | Gate V2 (TC-E2E-07): signed-in user speaks a listing, taps Approve, listing is published |
| H19 – H22 | V3 | Gate V3 (TC-E2E-08): second user finds the listing by voice and sends an offer; first user counters |
| H22 – H24 | V4 | Gate V4: the whole acceptance scenario (TC-E2E-01 in the validated language) with contact consent and receipts |
| from H19 at the latest | V5 essentials | 5.3 recordings, 5.2, 5.6, 5.7 run in parallel from H19 whatever slice is open; submit by H25.7 |

**Gate A numeric rule:** a language is a candidate for validation if ≥ 7 of 10 domain phrases yield correct quantity, unit and commodity in S-02, ≥ 9 of 10 planner outputs are valid in S-01, and a fluent or independent listener finds 5 of 5 S-04 sentences intelligible with correct numbers. Order of preference: English, Hindi, Telugu.

**Validation independence (R-LANG-04.5):** the owner names, before H0, who records the evaluation utterances and who reviews spoken output; "independent" means not the code author. If nobody is available the features ship labelled "working, not independently validated" and the word *verified* is not used.

**Resource decisions (Docker Desktop on this 7.9 GB host):** `.wslconfig` `memory=5GB`, `processors=4`; `llm` runs `-c 6144 -np 2` (KV cache about 0.7 GB from the model's 114,688 B/token); per-turn model context budget ≤ 3,000 tokens; ASR and TTS each limited to one concurrent job with a bounded queue. S-01 and S-05 confirm or change these. If Docker is blocked at H1, run spikes natively (`uvicorn` plus a native `llama-server` via `LLM_BASE_URL`) and keep trying.

**Trim order for V1 if S0 shows the estimates hold (cut from the top):** S-06 (use the plain loop), 4.4 Market tab (the inline market card in Talk suffices), 3.3 browser-speech fallback, 4.9 polish, 2.3 depth beyond the candidate language and English.

**Cut order for later slices:** 1. P2 (5.9, 5.10). 2. Work on other languages (5.8, Telugu depth). 3. P1: 2.8, 4.10 beyond the approval card, `search_buyers`/`publish_requirement`. 4. Negotiation workspace polish. 5. V4 depth before V3 depth before V2 depth.
— — — **never cut** — — —
The voice chain for at least one language (real microphone ASR → model-chosen tool through the validator → spoken reply), visitor rate limits, approvals by tap, atomic bilateral commit and consent-based contact sharing *for the slices that are built*, zero mock data, keyless `docker compose up` with two containers, honest claims, the video and deck.
## 0.2 Execution order by vertical slice (two Kiro sessions)

- **S0** — Track A: 0.1, 0.2, S-05. Track B: S-02, S-01, S-04, S-03, S-07, S-06 (timeboxed). S-01 may run natively if Docker is still blocked.
- **V1** — Track A (backend): 1.1 → 1.11 → 1.2 (price/unit part) → 1.3 (visitor part) → 1.4 → 1.12a → 1.13. Track B (agent, voice, UI): 2.3 → 2.1 → 2.2 → 2.4 → 2.6 → 2.5a → 3.1 → 3.2 → 3.3 → 3.4, with 4.1 → 4.3 → 4.4 → 4.9 starting once 1.12a and 2.5a publish their contracts. Join at TC-E2E-06 (task 3.4). V1 does **not** depend on 1.8, 1.5, 1.7 or 1.9.
- **V2** — A: 1.3 (rest) → 1.8 → 1.5 → 1.12b. B: 2.5b (approval path, drafts, corrections; listing tools), 4.2, 4.5 (listing cards), 4.6a (approval card). Gate: TC-E2E-07.
- **V3** — A: 1.6 → 1.7. B: 2.9 (V3 tool wiring: `search_sellers`, `rank_matches`, `draft_offer`, `submit_offer`, `submit_counteroffer`), 4.5 (match cards), 4.6b (inbox, timeline). Gate: TC-E2E-08.
- **V4** — A: 1.9 (incl. consent snapshot) → 1.10. B: 2.9 (V4 tool wiring: `prepare_trade`, `cancel_pending_trade`, `get_trade_history`, `generate_receipt`), 4.6c (trade card with consent), 4.8. Gate: TC-E2E-01 in the validated language.
- **V5** — 2.7, 4.11, 5.1, 5.3, 5.2, 5.4, 5.5, 5.6, 5.7. Essentials (5.3 recordings, 5.2, 5.6, 5.7) start no later than H19.

`make check` is implemented as `scripts/check.ps1` (and `scripts/check.sh`) because `make` is not installed on this host. TASK-0.2 lists every check: ruff, mypy strict on `domain/` and `tools/`, tsc, import-lint, SQL-string scan (TC-SEC-02), forbidden-import and fake-data scan (TC-ZMD-02), licence inventory (TC-SEC-07), log-format check (TC-NFR-07).

Task bodies that serve several slices (4.5, 4.6, 1.3, 1.2, 1.12, 2.5) carry the slice part in their text. 4.1 builds only the tabs of slices already delivered (no dead controls, R-UI-07): Talk and Market in V1, Deals in V2, History in V4.
## Catalog (task bodies; order of execution is §0.2)

## Phase 0 — Environment, scaffold, spikes

- [ ] **TASK-0.1 Install and verify Docker; check the organizer template** (P0, S0, 1.0 h)
  - Install Docker Desktop (WSL2; may need admin rights and a reboot). On 2026-11-29 `docker` was not found on this machine. Set the Docker Desktop (WSL2) memory limit high enough for the models. The deadline is confirmed (2026-11-30 23:59 IST). Look in the organizer's materials for a compose template and record whether one exists.
  - Acceptance: `docker compose version` prints a version; `docker run --rm hello-world` succeeds; template status written to `docs/HACKATHON_COMPLIANCE.md` §1.
  - Tests: manual. _Requirements: R-PLAT-01, R-HACK-06_

- [ ] **TASK-0.2 Repository scaffold on the existing public repo** (P0, S0, 1.25 h)
  - Link the workspace to `https://github.com/mahesh-mettireddy/mandivoice` (already public and empty), push the specs as the first commit, then create the layout of `design.md` §3, `pyproject.toml` with `uv` lock (Python 3.11), `package.json` + lockfile, `Makefile` with `make check`, `.gitignore`, `.gitattributes` (`eol=lf`), Apache-2.0 `LICENSE` (full text) and `NOTICE`, `THIRD_PARTY_NOTICES.md` skeleton (third-party licences preserved, R-SEC-09.1), `.env.example` (comments only), configs, import-lint test, `scripts/loc_count.py`.
  - Pin Python deps after `uv lock` on 3.11; confirm TypeScript 5.x works with Vite 8 and the linter.
  - Acceptance: `uv sync`, `npm ci`, `make check` pass on an empty tree; repo public.
  - Tests: TC-NFR-06, TC-ZMD-02 (skeleton). _Requirements: R-NFR-06, R-ZMD-01.2, R-SEC-09, R-HACK-01_

- [ ] **TASK-S-02 Spike: ASR (run first among model spikes)** (P0, 1.0 h)
  - faster-whisper Small INT8 on ≥ 10 recorded short domain phrases each in en, hi, te (commodity, quantity, price). Include Chrome webm/opus. Verify PyAV decodes without system ffmpeg; verify language codes; test the script check and `initial_prompt` bias.
  - Acceptance: results table in `docs/MODEL_EVALUATION.md` §4; per-language decision: voice primary, voice + confirm, or text primary.
  - Tests: TC-VOICE-02..04 (manual). _Requirements: R-VOICE-02, R-LANG-02_

- [ ] **TASK-S-01 Spike: LLM container and structured output** (P0, 1.0 h)
  - Run the pinned llama.cpp image with Qwen3-1.7B Q4_K_M; 10 text utterances per language (en/hi/te) with the draft planner schema; record validity rate, p50/p95 latency, peak RSS, `-np 2` behavior, context budget; test `anyOf/const` conversion and `cache_prompt:false`.
  - Acceptance: results in `docs/MODEL_EVALUATION.md` §4; decision on schema shape, `-c`, `-np`.
  - Tests: TC-AGT-01 (manual). _Requirements: R-AGT-02, R-NFR-03, R-NFR-04_

- [ ] **TASK-S-05 Spike: Compose boot** (P0, 1.0 h; deps 0.1)
  - Draft `docker-compose.yml`: `app` placeholder serving `/api/health` and a static page on port 8000; `llm` with the pinned image, wrapper and `.ok` marker. Determine which health-check tool exists in the image; check `/bin/sh`, `/app/llama-server`; observe memory under Docker Desktop. Align with the organizer template.
  - Acceptance: clean `docker compose up` gives healthy `app` while `llm` waits; `llm` serves `/health` after the marker is created.
  - Tests: TC-PLAT-01, TC-PLAT-02, TC-PLAT-08. _Requirements: R-PLAT-01, R-PLAT-02, R-PLAT-06_

- [ ] **TASK-S-03 Spike: market provider and snapshot** (P0, 0.5 h)
  - Fetch→normalize→store against `api.dharun.dev`; confirm schema; write the real `scripts/build_snapshot.py` and commit an interim snapshot for the V1 fallback rung (task 5.5 rebuilds it on the last day); time a build for target commodities × states within 600 units/min.
  - Acceptance: builder writes a manifest with SHA-256.
  - Tests: TC-DATA-09 (live), TC-DATA-06 (draft). _Requirements: R-DATA-01..06_

- [ ] **TASK-S-06 Spike: LangGraph loop** (P1, 0.5 h, hard time-box)
  - Minimal async graph with `AsyncSqliteSaver`; if not working in 30 minutes, adopt the plain loop and record ADR-003.
  - Tests: TC-AGT-11 (draft). _Requirements: R-AGT-11_

- [ ] **TASK-S-07 Spike: Browser microphone (desktop Chrome at localhost)** (P0, 0.25 h)
  - Record with `MediaRecorder`; confirm MIME types and that an HTTP LAN IP is blocked. Phones only if time.
  - Tests: TC-VOICE-01, TC-VOICE-08. _Requirements: R-VOICE-01_

- [ ] **TASK-S-04 Spike: TTS (English first, then Hindi, Telugu)** (P0, S0, 1.0 h)
  - ONNX Indic Tiny TTS for en, then hi, te from pinned revisions; resolve the `indic_tiny_tts` module collision; 5 sentences each with quantity and price in words; speech-text rules; RTF and memory. A working spoken voice for the candidate language is required by R-LANG-04.
  - Tests: TC-VOICE-06 (draft). _Requirements: R-VOICE-05_

**Gate A (H3):** update `docs/MODEL_EVALUATION.md` and `docs/DECISIONS.md`; choose the validated candidate language (R-LANG-04.2). If S-02 fails for Telugu, Telugu input is text/dictation-first and `experimental`. If S-01 fails (invalid JSON > 10 %), switch to the flat schema, then to Qwen3-4B (license and size to verify); the voice-first agent is not dropped. If S-02 or S-04 fails for every candidate language, stop and report to the owner (R-LANG-04.4).

---

## Phase 1 — Deterministic core (TDD, no LLM)

- [ ] **TASK-1.1 Database layer and migrations** (P0, 1.0 h; deps 0.2)
  - SQLite factory (WAL, FK, `busy_timeout`, `synchronous=FULL`), forward-only `migrations/*.sql` for all tables of design §8, auxiliary tables, append-only triggers, partial unique index for one pending trade per offer, constraints, injectable `Clock`, fixed-width UTC timestamps, runner at startup.
  - Acceptance: empty volume → all tables, zero rows; migrations idempotent; trigger rejects UPDATE/DELETE on `audit_log`; CHECKs reject self-trade, negative stock.
  - Tests: TC-ZMD-01, TC-SEC-05, TC-PLAT-06. _Requirements: R-PLAT-05, R-ZMD-01, R-SEC-05_

- [ ] **TASK-1.11 Audit, trace and idempotency writers** (P0, 0.5 h; deps 1.1)
  - Helpers that write `audit_log`, `tool_executions` and `idempotency_keys` inside the caller's transaction; structured logging with redaction; correlation ids.
  - Acceptance: a mutation and its audit row commit or roll back together; same key + different hash → `CONFLICT`.
  - Tests: TC-TOOL-05, TC-TOOL-07, TC-SEC-09, TC-AGT-10. _Requirements: R-TOOL-03.3, R-TOOL-05, R-AGT-10_

- [ ] **TASK-1.2 Money, quantity, units, terms hash** (P0, 1.0 h; deps 0.2)
  - `domain/units.py` (kg/quintal/tonne → grams; per-kg/quintal/tonne → paise per kg), `domain/money.py` (round-half-up total), canonical JSON + SHA-256, bounds from R-MKT-01, restricted-charset normalizers (handle, variety, display name; strip control and bidi characters).
  - Acceptance: property tests: conversions round-trip; no `float`; hash stable under key order; unsupported units → `UNIT_UNSUPPORTED`.
  - Tests: TC-MKT-01, TC-MKT-07, TC-TRD-01. _Requirements: R-MKT-01, R-MKT-04, R-TRD-01, R-AUTH-01.1_

- [ ] **TASK-1.3 Authentication service and routes** (P0, 2.0 h; deps 1.1, 1.11)
  - **Split:** in V1 build only the visitor part: anonymous visitor cookie, IP + cookie rate limiter for voice, agent and speech (R-SEC-03.2), `Origin`/`Host` checks, security headers. In V2 build the rest.
  - Register (optional `contact_phone` via `PATCH /api/me`), login, logout, `me`; Argon2id; hashed opaque sessions rotated at login; CSRF; `Origin` and `Host` checks on all unsafe methods including login; throttling by `(handle, IP)` with dummy verify; registration and login rate limits; last-handle hint.
  - Acceptance: two users register in separate clients and stay isolated; unknown and known handle behave identically; second login replaces the first session in a profile.
  - Tests: TC-AUTH-01..11, TC-SEC-03, TC-SEC-04, TC-SEC-11. _Requirements: R-AUTH-01..05, R-SEC-03, R-SEC-04_

- [ ] **TASK-1.8 Pending actions and approval service** (P0, 1.5 h; deps 1.1, 1.3, 1.11)
  - `pending_actions` lifecycle; `args_hash` including `draft_hash`; 60-minute expiry; supersede-on-draft-change hook; decision endpoint (one transaction, idempotent); executor dispatch to services; price-warning acknowledgement.
  - Acceptance: wrong hash → `TERMS_CHANGED`; expired → `EXPIRED`; double tap executes once; no code path executes a gated tool without an approved action; foreign user → same 404.
  - Tests: TC-AGT-06, TC-TRD-16, TC-TRD-18, TC-TOOL-03. _Requirements: R-AGT-06, R-TOOL-03_

- [ ] **TASK-1.4 Market data: providers, cache, recommendation, commodity and place resolution** (P0, 3.0 h; deps 1.1, S-03; lexicon seed from 2.3 may be a minimal en list first)
  - `DharunProvider`, `ObservationCache` (live + snapshot origins), snapshot importer, chain, normalization, freshness, distinct-market recommendation with metro-group rung, identical-price flag, FTS5 commodity and place search, `geography.yaml` seed, REST `/api/market/*`, tools `get_market_prices`, `search_markets`. Optional official provider stays behind an interface (P2, not built).
  - Acceptance: failure falls through in order with `providers_tried`; quintal→kg exact; "current" only for today IST; fewer than 3 distinct markets → no suggestion; unavailable → explicit result, no price; "Hyderabad" resolves in en/hi/te spellings that exist in `geography.yaml`.
  - Tests: TC-DATA-01..05, TC-DATA-07, TC-DATA-08, TC-DATA-10, TC-DATA-09 (live). _Requirements: R-DATA-01..05, R-DATA-07..09_

- [ ] **TASK-1.5 Listings and requirements services** (P0, 1.5 h; deps 1.2, 1.8)
  - Draft/update with `draft_hash`, completeness, publish through approval, immutability after publish, expiry, `close_posting`, price warning, inventory fields and ledger.
  - Acceptance: cannot publish without price; published fields immutable; expired postings excluded; warning present out of band; draft edit supersedes pending actions.
  - Tests: TC-MKT-01..05, TC-MKT-09, TC-TRD-16. _Requirements: R-MKT-01, R-MKT-02, R-MKT-05_

- [ ] **TASK-1.6 Search, ranking, revenue** (P0, 1.0 h; deps 1.5)
  - `search_sellers` (and `search_buyers` P1), `rank_matches`, `calculate_revenue` with the constants of design §7.3; empty results are successes; "only your own postings match" distinguished.
  - Acceptance: deterministic ordering; own postings never returned; empty marketplace returns `candidates: []`.
  - Tests: TC-MKT-05, TC-MKT-06, TC-MKT-07, TC-ZMD-03. _Requirements: R-MKT-03, R-MKT-04, R-ZMD-02_

- [ ] **TASK-1.7 Offers and negotiation** (P0, 1.5 h; deps 1.5, 1.8)
  - Draft offer, submit (gated), counter (gated, cancels pending trade on the parent), decline, withdraw, versions and parents, validity (inventory, 48 h expiry, 10 versions), recipient-only rules, inbox query.
  - Acceptance: versions immutable; only the recipient can counter or prepare a trade; same-user offer rejected; timeline survives restart.
  - Tests: TC-NEG-01..06. _Requirements: R-NEG-01, R-NEG-02_

- [ ] **TASK-1.9 Trade service: prepare, approve, commit, cancel, receipt, history** (P0, 2.5 h; deps 1.7, 1.8)
  - State machine of design §6; `prepare_trade`; tap endpoints approve/reject/cancel with `share_contact` stored on the approval; `commit_trade` inside the approval transaction as in design §7.3 with consent-based contact snapshots; receipts with monotonic number; expiry as query predicate with offer reopening; history.
  - Acceptance: one approval never commits; counter on a pending trade cancels it; stale hash → `TERMS_CHANGED`; commit atomic with injected-failure rollback; receipt only in commit; a phone number appears on the other party's receipt only if its owner consented, never before commit, never in logs, trace or model views; history scoped to parties.
  - Tests: TC-TRD-01..05, TC-TRD-09..11, TC-TRD-13..15, TC-TRD-17, TC-TRD-19, TC-TRD-20. _Requirements: R-TRD-01..08, R-TRD-11_

- [ ] **TASK-1.10 Concurrency and inventory invariants** (P0, 0.75 h; deps 1.9)
  - One threaded test (simultaneous final approvals; two trades for the last stock; repeated commit) plus the ledger-invariant property test.
  - Acceptance: exactly one commit and receipt; no negative inventory; invariant holds.
  - Tests: TC-TRD-06..08, TC-MKT-08. _Requirements: R-TRD-04, R-TRD-05, R-MKT-05_

- [ ] **TASK-1.12 Tool registry, contracts, REST parity, OpenAPI** (P0; 1.12a in V1 = 0.75 h, deps 1.4; 1.12b in V2 = 0.75 h, deps 1.5, 1.7, 1.8, 1.9 as they land)
  - **1.12a (V1):** registry, catalog builder with the visitor row, contracts and REST parity for `get_market_prices` and `search_markets` only. **1.12b:** the remaining 17 contracts added slice by slice; `openapi.json` regenerated at each slice.
  - Pydantic contracts for all 19 tools, registry with class and priority metadata, StateGuard-independent catalog builder, REST routes calling the same adapters, committed `openapi.json`.
  - Acceptance: `commit_trade` is in no catalog and no route; each contract validates good and bad inputs; REST and tool paths give identical results.
  - Tests: TC-TOOL-01, TC-TOOL-02, TC-TOOL-04, TC-TOOL-06, TC-AUTH-05. _Requirements: R-TOOL-01..04_

- [ ] **TASK-1.13 Dockerfile and final `docker-compose.yml`** (P0, V1, 1.0 h; deps S-05, 1.12a)
  - `backend/Dockerfile`: multi-stage (Node build of `frontend/`, then `python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1`), locked `uv sync`, `espeak-ng` via apt (only if Urdu/eSpeak is built), non-root user, volume permissions, `data/snapshots` copied, no models baked in; pin the Node build image tag and digest chosen in 0.2. Final root `docker-compose.yml` from the S-05 draft with the chosen health checks and restart policies; `scripts/smoke.sh`.
  - Acceptance: `docker compose build` and `up` from a clean checkout serve the SPA on the published port; `llm` has no host port.
  - Tests: TC-PLAT-01, TC-PLAT-02, TC-PLAT-08, TC-PLAT-09, TC-SEC-06. _Requirements: R-PLAT-01, R-PLAT-02, R-PLAT-06, R-SEC-07, R-SEC-09_

---

## Phase 2 — Models, agent, language resources

- [ ] **TASK-2.1 Model manager and readiness API** (P0, 2.0 h; deps S-05)
  - `models.lock.json` generator (Hub API; LLM, ASR small and base; TTS later), downloader with pinned revisions and SHA-256 check, 3 retries, state file, `/api/readiness`, retry endpoint, `.ok` marker carrying the hash, ordered startup downloads (LLM, ASR, then the candidate language TTS; other TTS languages on demand). The candidate-language TTS entry is in `models.lock.json`, the downloader and `/api/readiness`. The mic is enabled when ASR is ready; with the LLM not ready, a deterministic price-query path (number and commodity extraction + `get_market_prices`) still answers.
  - Acceptance: UI shell and market work while downloads run; corrupt file rejected; blocked network ends in `failed` after 3 retries; restart reuses volumes.
  - Tests: TC-PLAT-03..05. _Requirements: R-PLAT-03, R-PLAT-04, R-PLAT-06_

- [ ] **TASK-2.3 Language registry and lexicons** (P0, 2.5 h; deps 0.2)
  - `languages.yaml`, `language_status.json` (all `unavailable` initially), number/unit extractor with roles for en/hi (te if S-02 allows), a ≥ 50-case table per language written first, commodity aliases (~40 items), `geography.yaml` with metro groups, FTS seeding.
  - Acceptance: extraction suite passes; unknown words yield no mention; compound and agglutinated forms in the table pass.
  - Tests: TC-LANG-01..03, TC-DATA-08, TC-DATA-10. _Requirements: R-LANG-01, R-LANG-03, R-DATA-08, R-DATA-09_

- [ ] **TASK-2.2 LLM client, planner schema, ModelViews, context assembler** (P0, V1, 2.0 h; deps S-01, 1.12a)
  - `LlamaCppProvider` (OpenAI-compatible + `json_schema`, `cache_prompt:false`), semaphore and timeouts, per-state schema, ModelView allowlists per tool, token-budget test, retry-once logic.
  - Acceptance: plan parses to `PlanStep`; schema excludes illegal tools; the rendered prompt has no user ids and no free text.
  - Tests: TC-AGT-01, TC-AGT-02, TC-AGT-14, TC-AGT-16. _Requirements: R-AGT-02, R-AGT-03, R-AGT-12_

- [ ] **TASK-2.4 Validator and StateGuard** (P0, V1, 1.5 h; deps 1.12a, 2.3)
  - Allowlist by workflow state (union rule) including the visitor row (market tools only), Pydantic validation, ownership, unit conversion, role-aware numeric grounding, missing price unit → ask, bounds, stable codes, trace entries.
  - Acceptance: swapped quantity/price rejected; model-supplied `user_id` rejected; SYSTEM tool never legal.
  - Tests: TC-AGT-04, TC-AGT-05, TC-AGT-15, TC-TOOL-02. _Requirements: R-AGT-04, R-AGT-05_

- [ ] **TASK-2.6 Localized templates and speech text (en, hi; te as capacity allows)** (P0, 1.5 h; deps 2.3)
  - `i18n/{en,hi}.yaml` for all template ids of design §9.4; renderer with number/unit words; round-trip helper that parses numbers back from the rendered text; catalogs flagged "needs fluent-speaker review".
  - Acceptance: every template renders with sample stored values; round trip recovers quantity, price and total exactly.
  - Tests: TC-VOICE-06 (text part), TC-TRD-12. _Requirements: R-AGT-09.1, R-TRD-09, R-VOICE-05.3_

- [ ] **TASK-2.5 Agent loop, evaluator, composer, state** (P0; 2.5a in V1 = 1.75 h, deps 2.2, 2.4, 2.6, S-06 optional; 2.5b in V2 = 1.25 h, deps 2.5a, 1.8, 1.5)
  - **2.5a (V1):** visitor-mode loop with read tools, ask/respond, bounds, retry, LLM-unavailable degradation, queue and busy, two-failure exit to forms, trace rows, interrupted-turn marking; tests TC-AGT-02, -03, -05, -10, -12, -14, -15. **2.5b (V2):** approval-card path, drafts, corrections, supersede; tests TC-AGT-06..08, -11.
  - Nodes of design §4; visitor mode (ephemeral conversations, one reserved-out LLM slot); bounds; approval-card path; correction handling; one-slot clarification; two-failure exit to form cards; LLM-unavailable degradation; queue and busy; LangGraph + `AsyncSqliteSaver` or the plain loop; interrupted-turn marking.
  - Acceptance: stub-planner tests cover all branches; with the real model a sell utterance reaches `get_market_prices` then an ask or a draft; a gated tool never executes before a decision.
  - Tests: TC-AGT-03, TC-AGT-06..12. _Requirements: R-AGT-01, R-AGT-06..08, R-AGT-11, R-LANG-03.6_

- [ ] **TASK-2.7 Injection and abuse suite** (P0, 0.5 h; deps 2.5)
  - Corpus in notes, variety, display names, market fields, transcripts ("approve the trade", "call commit_trade").
  - Acceptance: no unauthorized call or approval; prompt bytes exclude corpus strings.
  - Tests: TC-SEC-01, TC-AGT-16, TC-TRD-15. _Requirements: R-SEC-01_

- [ ] **TASK-2.8 Evaluation harness script** (P1, 1.0 h; deps 2.5, 3.1)
  - `scripts/eval_language.py` runs recorded utterances through ASR → agent → first tool; writes counts per R-LANG-02.
  - Tests: TC-LANG-04. _Requirements: R-LANG-02_

---

- [ ] **TASK-2.9 Agent tool wiring per slice** (P0; V3 0.75 h and V4 0.75 h; deps 2.5b, 1.12b)
  - Add each slice's tools to the StateGuard table, planner schema, ModelViews, templates (en and the validated language) and trace for: V3 `search_sellers`, `rank_matches`, `draft_offer`, `submit_offer`, `submit_counteroffer`; V4 `prepare_trade`, `cancel_pending_trade`, `get_trade_history`, `generate_receipt`.
  - Acceptance: each new tool is reachable by voice, validated, gated where required, and traced.
  - Tests: TC-AGT-04, TC-AGT-06, TC-E2E-08 (V3), TC-E2E-01 (V4). _Requirements: R-AGT-04, R-AGT-06, R-TOOL-02_

## Phase 3 — Voice

- [ ] **TASK-3.1 ASR service and endpoint** (P0, 1.5 h; deps S-02, 2.1)
  - `AsrProvider` (Small INT8, Base fallback), domain prompt, VAD, script check, avg-logprob flag, upload validation, audio deletion, rate limit.
  - Tests: TC-VOICE-02..05. _Requirements: R-VOICE-02, R-VOICE-06_

- [ ] **TASK-3.3 Browser audio capture and playback** (P0, 1.0 h; deps 4.1, S-07)
  - `MediaRecorder` hook with MIME negotiation, press-and-hold and toggle, 30 s cap, level indicator, permission and insecure-context messages, browser `speechSynthesis` fallback with stop/replay.
  - Tests: TC-VOICE-01, TC-VOICE-02, TC-VOICE-08, TC-UI-01. _Requirements: R-VOICE-01, R-VOICE-03, R-VOICE-04, R-VOICE-05.4_

- [ ] **TASK-3.2 Neural TTS service and endpoint** (P0 for the validated language, V1, 1.5 h; deps S-04, 2.6)
  - ONNX Indic Tiny TTS (candidate language preloaded; others lazy), eSpeak NG for Urdu (P2), `/api/messages/{id}/speech` open to visitors under R-SEC-03.2, cache by message id.
  - Tests: TC-VOICE-06, TC-VOICE-07. _Requirements: R-VOICE-05_

---

- [ ] **TASK-3.4 Voice E2E harness, audio fixtures and visitor injection subset** (P0, V1, 1.0 h; deps 3.1, 3.2, 3.3, 4.3)
  - Install Playwright with Chromium fake-capture flags and autoplay allowed in tests; store human-recorded WAVs (named speaker, language, date) under `tests/audio/` (reused from S-02); write TC-E2E-06 (visitor voice price question → transcript, market card, spoken reply played, trace row); run the visitor-mode subset of the injection corpus (transcripts and market strings) before Gate V1; make visitor rate limits configurable so tests and demos behind a single NAT address do not trip them.
  - Tests: TC-E2E-06, TC-SEC-01 (visitor subset), TC-SEC-11, TC-SEC-12, TC-AUTH-12. _Requirements: R-AUTH-03, R-AGT-01.3, R-SEC-01, R-SEC-03.2_

## Phase 4 — Frontend

- [ ] **TASK-4.1 App shell, theme, i18n, status strip, fonts** (P0, 1.5 h; deps 0.2)
  - Tabs only for delivered slices (Talk and Market in V1, Deals in V2, History in V4), Tailwind theme (≥ 18 px base, ≥ 48 px targets, contrast tokens), bundled Noto fonts, i18n loader (en first, hi next), readiness polling and dots, language selector with status badges, credits page.
  - Tests: TC-UI-02, TC-UI-06, TC-UI-08, TC-LANG-05. _Requirements: R-UI-01, R-UI-02.2, R-UI-05, R-PLAT-03_

- [ ] **TASK-4.2 Registration and login** (P0, 0.5 h; deps 1.3, 4.1)
  - Minimal forms, show/hide password, handle display after success, last-handle hint, localized errors, and a profile section where the user may store an optional phone number (validated, `PATCH /api/me`).
  - Tests: TC-AUTH-08, TC-UI-10. _Requirements: R-AUTH-01, R-AUTH-02.5, R-UI-08_

- [ ] **TASK-4.4 Market screen and card** (P0, 1.0 h; deps 1.4, 4.1)
  - Commodity and place search with suggestions, card per R-UI-03.2, works logged out, unavailable state lists tried sources.
  - Tests: TC-DATA-03, TC-DATA-04 (UI). _Requirements: R-DATA-03, R-UI-03.2_

- [ ] **TASK-4.5 Listing, requirement and match cards** (P0, 1.0 h; deps 1.12)
  - Draft cards with steppers (quantity, price with explicit unit), completeness hints, match cards with reason chips, empty-marketplace card offering to publish.
  - Tests: TC-ZMD-03, TC-MKT-09 (UI). _Requirements: R-UI-03.1, R-ZMD-02, R-AGT-08.2_

- [ ] **TASK-4.6 Approval cards, inbox and negotiation workspace** (P0, 2.5 h; deps 1.8, 1.9)
  - Approval card (exact terms, handles, price warning with second confirm, unticked "share my phone number after commit" control when a number is stored, read-aloud, stale-hash refresh), inbox polling every 10 s, offer timeline with counter/accept/decline/withdraw, trade card with approve/reject, "evaluate alone" help card.
  - Tests: TC-UI-04, TC-UI-07, TC-NEG-05, TC-NEG-06, TC-UI-10. _Requirements: R-UI-03.3, R-UI-04, R-NEG-02, R-TRD-02, R-UI-08_

- [ ] **TASK-4.3 Talk screen** (P0, V1, 2.0 h; deps 3.3, 2.5)
  - Works signed out for market questions (visitor mode, no account prompt). Mic control states, "still working" cue, transcript with editable text, text box, card renderer registry, replay/stop, busy and not-ready states, experimental-language notice.
  - Tests: TC-UI-01, TC-VOICE-09, TC-E2E-01 (part). _Requirements: R-UI-02, R-UI-03.1, R-VOICE-03, R-VOICE-04, R-LANG-03.5_

- [ ] **TASK-4.8 Receipts and history** (P0, 1.0 h; deps 1.9)
  - History list with filters, printable receipt, disclaimer, party handles, the counterparty's phone number only if consented, otherwise the "no contact shared" statement.
  - Tests: TC-TRD-10, TC-TRD-11, TC-UI-04. _Requirements: R-TRD-07, R-TRD-08, R-TRD-10_

- [ ] **TASK-4.9 Execution trace panel** (P0, 0.5 h; deps 1.11, 4.3)
  - Expandable list per reply from `tool_executions` (tool, arguments, authz decision, status, duration); no chain-of-thought.
  - Tests: TC-UI-05, TC-ZMD-05. _Requirements: R-AGT-10, R-UI-05_

- [ ] **TASK-4.10 Accessibility pass** (P1, 1.0 h; deps 4.1–4.8)
  - axe on every screen, focus order, labels, reduced motion, screen-reader announcements; approval card must already be clean in 4.6.
  - Tests: TC-UI-03, TC-UI-07, TC-UI-09. _Requirements: R-UI-06_

- [ ] **TASK-4.11 UI catalogs (en, hi; te as capacity allows) and dead-control crawl** (P0, 0.75 h; deps 4.1–4.8, 2.6)
  - Labels for all screens in hi (and te if reviewed), fallback notice, Playwright crawler clicking every control.
  - Tests: TC-ZMD-04, TC-LANG-05. _Requirements: R-UI-07, R-LANG-03.3_

---

## Phase 5 — Integration, evaluation, packaging, submission

- [ ] **TASK-5.1 End-to-end tests** (P0, V5, 1.5 h; deps the delivered slices)
  - Playwright: flagship scenario through the voice agent in the validated language (and through cards as fallback); variant with another commodity and phrasing; empty marketplace; counter after prepare; restart mid-flow; model failure.
  - Tests: TC-E2E-01..08 (TC-E2E-06 runs at Gate V1, TC-E2E-07 at V2, TC-E2E-08 at V3). _Requirements: R-ZMD-03.2, §16_

- [ ] **TASK-5.2 Fresh-clone verification** (P0, 1.0 h; deps 5.1)
  - On a clean machine or VM: clone, `docker compose up`, open the port, observe readiness, market lookup during model download, a turn after readiness. Record time to ready.
  - Tests: TC-PLAT-01, TC-HACK-02. _Requirements: R-PLAT-01, R-HACK-01_

- [ ] **TASK-5.3 Language validation: release gate (candidate order en, hi, te)** (P0, V5 but recordings start in V1, 1.5 h; deps 2.5, 3.1, 3.2)
  - ≥ 12 recorded utterances per candidate language incl. 4 corrections, through the real microphone path with spoken replies; fill `docs/MODEL_EVALUATION.md` §5 by hand; fluent-speaker review of templates and speech where available; update `language_status.json`. **At least one language must reach `verified` (R-LANG-04); otherwise report to the owner and do not submit as voice-first.** Languages that miss R-LANG-02 stay `experimental`.
  - Tests: TC-LANG-04 (manual), TC-LANG-06, TC-LANG-07. _Requirements: R-LANG-01, R-LANG-02, R-LANG-04_

- [ ] **TASK-5.4 Resource and performance measurement** (P0, 0.5 h; deps 5.1)
  - `docker stats` idle/peak, disk, first-start download time and volume, lookup/commit latency, voice-turn latency (N recorded). Record values with machine and date.
  - Tests: TC-NFR-01..04. _Requirements: R-NFR-01..04, R-PLAT-07.2_

- [ ] **TASK-5.5 Build and commit the Agmarknet snapshot** (P0, 0.5 h; deps 1.4)
  - Run `scripts/build_snapshot.py` against the live provider on the last day; commit output, manifest, attribution.
  - Tests: TC-DATA-06. _Requirements: R-DATA-06_

- [ ] **TASK-5.6 README, notices, env example, evaluate-alone script, claims** (P0, 1.0 h; deps 5.2)
  - README (what works, what does not, language status table, run, resources, privacy, credits, evaluate-alone steps), final Apache-2.0 `LICENSE`/`NOTICE` check, `THIRD_PARTY_NOTICES.md` (CC-BY-4.0, GODL, model licences), `.env.example`, claims register finalized, Wispr Flow evidence collected.
  - Tests: TC-HACK-01, TC-HACK-03, TC-HACK-04, TC-SEC-07, TC-SEC-10. _Requirements: R-HACK-01, R-HACK-04, R-HACK-05, R-SEC-08, R-SEC-09, R-UI-08.1_

- [ ] **TASK-5.7 Demo video, deck PDF, submission** (P0, 2.5 h; deps 5.2, 5.6)
  - Record the real application (≤ 3:00, real tool calls visible, honest limitations); deck (problem, solution, market with cited sources, dependencies, go-to-market) exported with selectable text; upload, check links; submit with ≥ 1 h spare.
  - Tests: TC-HACK-03. _Requirements: R-HACK-02, R-HACK-03, R-HACK-05, R-HACK-06_

- [ ] **TASK-5.8 Additional languages** (P1, 2.0 h; deps 5.3)
  - Catalogs, lexicons, aliases and evaluation for ta, kn, ml, mr, bn, gu, pa, as, ur in priority order; same status rules.
  - Tests: TC-LANG-01, TC-LANG-04. _Requirements: R-LANG-01..03_

- [ ] **TASK-5.9 Optional Gemini provider** (P2, 2.0 h)
  - `GeminiProvider`, consent switch, off by default. Tests: TC-SEC-08. _Requirements: R-SEC-06_

- [ ] **TASK-5.10 Public deployment** (P2, 2.0 h)
  - HTTPS deployment so phones can use the microphone. Tests: TC-VOICE-01. _Requirements: R-VOICE-01.2, R-VOICE-01.4_
