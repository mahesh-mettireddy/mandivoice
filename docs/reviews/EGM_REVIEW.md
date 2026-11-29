# Elephant-Goldfish Review Log

Date: 2026-11-29. Target: the Kiro spec set (`requirements.md`, `design.md`, `tasks.md`) plus supporting docs.

## 1. What was actually done
- **Method source:** `google/elephant-goldfish-model` (README, `docs/harnesses.md`, `docs/designs/review.md` read). Elephant = this session, which holds project context and drafted the specs. Goldfish = reviewers started without this conversation.
- **Reviewer contexts:** Six Kiro sub-agents (`general-task-execution`) were started with self-contained prompts. They were told to fetch EGM persona and rubric files from GitHub and to read only named files. This is the "general-purpose subagent reads the persona" pattern that EGM documents for Codex and Muse. Kiro is **not** in EGM's supported-harness list, and the EGM plugin is not installed for Kiro (only its skills are).
- **Reviewers run (one round):**
  1. Skeptical architect (`zoom_out`, zoom-out standard): YAGNI, scope, contradictions.
  2. Naive reader (`comprehension`): requirements + design only. **Deviation:** its fetch of the persona URL was blocked by the host, so it used its own paraphrase format.
  3. Design critic, security and transaction lens (feature-spec standard).
  4. Design critic, model/data feasibility lens (feature-spec standard).
  5. Design critic, usefulness/accessibility/cold-start lens (feature-spec standard).
  6. Implementation readiness (readiness standard), including a cross-reference check.
- **Not run:** `inventive_catalyst`, `structural`, `style`, `codebase_details` (no code exists), the intermediate zoom-out after fixes, a second review round, and `egm-resolve`'s interactive triage. EGM's "two consecutive clean rounds" stop rule was **not** met; only one round happened, and the revised specs have not been re-reviewed.

## 2. Limitations (do not read this as independent assurance)
- All reviewers are the same model family as the author, so shared blind spots remain.
- Kiro steering files and the global `skill-routing` rule may have been visible to sub-agents (EGM issue #237 documents the same leak on other hosts). Whether the author's conversation leaked was not verified; the tool contract says contexts are isolated.
- Reviewer 6 saw some files missing because they had not yet been written. Reviewer 5 read only part of the requirements. Reviewer 4 relayed third-party model-card numbers I did not re-check.
- Reviewers can be wrong: reviewer 6 claimed no `server-v*` llama.cpp tag exists; the registry shows it does (`MODEL_EVALUATION.md` §2.2).
- A review does not replace tests (EGM states the same).

## 3. Findings and dispositions
Disposition: **Accepted** (fixed in specs), **Partial**, **Declined** (reason given), **Open** (needs the user or a spike).

| Reviewer | Finding | Disposition |
|---|---|---|
| 1 | P0 scope ≈ 2.7× the time budget | Accepted in part: tiers Core/MSS/Target, cut order, honest arithmetic (`tasks.md` §0.1). **Still over capacity** (MSS ≈ 58 h vs ≈ 42 h with two sessions). Open. |
| 1 | No way to change trade terms after `prepare_trade` (also reviewer 3 B2, reviewer 2) | Accepted: immutable terms, counter cancels the pending trade (ADR-018) |
| 1 | Planner should only emit intent/slots; code picks tools | Partial: commodity, place and numbers are code-resolved; tool choice stays with the model because the brief requires dynamic tool selection; StateGuard narrows it |
| 1 | Buyer-side requirement mirror is unnecessary | Accepted: requirement offers and `search_buyers` moved to P1 |
| 1 | LangGraph and `checkpoints.db` add nothing | Partial: LangGraph is frozen by the brief; 30-minute spike with plain-loop default on failure |
| 1 | Localization effort tripled; LLM prose undecidable | Accepted: prose P2, harness P1, TTS P1, count-based thresholds |
| 1 | Merge 4 tools; fold PRD/FRD/SRD/TRD | Declined: the brief names 17 tools and the nine documents; four tools are labelled thin wrappers |
| 1 | `close_posting` priority; dead states; trace panel priority; no CI | Accepted |
| 1 | Drop official provider; snapshot as cache | Accepted |
| 1 | Two approval mechanisms | Accepted (ADR-001 revised) |
| 1 | Gold-plated verification and security | Partial: concurrency tests slimmed, coverage gate P1, security core kept |
| 1 | Inventory invariant sign error; visitor agent; Docker not installed | Accepted |
| 2 | Undefined terms; missing tables, defaults, formulas; req/design mismatches | Accepted: glossary, tables, TTLs, rank formula, section refs fixed |
| 2 | Terms-change ambiguity, who may accept, hash naming | Accepted (recipient-only rules, one hash per mechanism) |
| 3 | B1 draft edited after the card (TOCTOU) | Accepted: `draft_hash` in `args_hash`, supersede on any change, TC-TRD-16 |
| 3 | B3 counterparty text reaches the prompt | Accepted: ModelViews, ADR-019, TC-AGT-16 on the rendered prompt |
| 3 | M1 pending-action atomicity; M2 commit omits expiry; M3 lockout griefing; M4 login CSRF/Host/rotation; M5 name spoofing; M6 swapped numbers; M7 idempotency; M8 audit | Accepted (requirements and design revised; new TCs) |
| 3 | Password re-entry for approvals | Declined: adds friction for low-literacy users; recorded as residual risk |
| 4 | B1 Telugu ASR likely weak | Accepted: S-02 first, Telugu text-first if it fails. Third-party WER figures not re-verified |
| 4 | B2 wrong citation for Telugu script collapse | Accepted: corrected and re-labelled |
| 4 | M2 model must not translate commodity; M3 determinism claim; M4 lexicon cases; M5 recommendation fragility; M6 geography | Accepted (deterministic resolution, `cache_prompt:false`, ≥50-case table, distinct markets and metro group, `geography.yaml`) |
| 4 | M7 single provider; M8 unmeasured resources | Partial: snapshot rebuilt on the last day; measurement task kept |
| 5 | B1 no contact path after commit | Partial: gap documented in PRD; optional contact sharing P1 (R-TRD-11) |
| 5 | B2 solo judge cannot evaluate | Accepted: R-UI-08, README script, session behavior |
| 5 | M1 mobile voice needs HTTPS | Accepted: claims limited to desktop localhost |
| 5 | M3 price unit; M5 language-status behavior; M7 accessibility specifics | Accepted |
| 5 | M2 matching inbox; M4 other units; M6 PIN/recovery | Deferred (P1 or out of scope, documented) |
| 6 | B1 missing files | Accepted: files created |
| 6 | B2 hours; B3 deadline | Accepted/Open (arithmetic published; deadline must be confirmed by the user) |
| 6 | M1–M5 dependency, test assignment, traceability, TTS conflict, missing Dockerfile task | Accepted (TASK-1.13 added; cross-check script found zero undefined ids) |
| 6 | M6 `server-v1.1.0` tag missing | Declined with evidence (registry HTTP 200); healthcheck tool and WSL2 memory risks accepted |
| 6 | M7–M9 zero-decision gaps, unscheduled human audio and reviewers, sequencing | Partial/Open: public repo moved to task 0.2; recording speakers and fluent reviewers are the user's to arrange |

## 4. After the fixes
A scripted cross-reference check found 98 requirement ids and 140 test cases with no undefined references and no orphan test cases; `R-SEC-08` lacked a test and received `TC-SEC-10`. No second Goldfish pass was run, so the revised text is unreviewed by fresh contexts.

## 5. Final fresh-context review of the owner's ten corrections (2026-11-29)

Two additional fresh Kiro sub-agents reviewed the corrected `requirements.md`, `design.md`, `tasks.md`, and `docs/TEST_PLAN.md`. One persona fetch was blocked; the other completed the implementation-readiness review. The reviewers also ran requirement/test-id extraction. Results: 99 requirement ids and 147 test ids referenced/defined with no undefined or orphan ids after the final additions.

### Conformance

| Correction | Result | Evidence |
|---|---|---|
| Voice-first is never sacrificed | **Partly met** | R-LANG-04 and the task cut rules make voice primary. Remaining capacity makes even V1 exceed the current estimate; this is the main go/no-go risk. |
| Real mic + dynamic tool + spoken output for one language | **Met in specification** | R-LANG-04, V1 Gate, S-02/S-01/S-04, TASK-3.2, TC-E2E-06/TC-LANG-07. Must still be run. |
| Anonymous voice market discovery | **Partly met** | Visitor mode, market tools, IP/cookie limits, global budget, pre-decode caps, bounded ASR/TTS queues and purge are specified. Docker NAT and actual limits remain implementation risks. |
| Consent-based contact sharing | **Met in specification** | Phone is shown on the approval card; exact number is snapshotted in `trade_approvals`; consent is per party, default off, post-commit only, and leak paths are named. Must be implemented and tested. |
| Vertical-slice task order | **Partly met** | V1 now has `1.12a`, `2.5a`, and `3.4`, and later tool wiring is split into `2.9`. The estimate still exceeds available time. |
| 12-language target, honest advertising | **Met in specification** | R-LANG-01/02/04; independent validation is defined. |
| Zero mock data, keyless Docker, governance, two containers | **Met in specification** | Existing R-ZMD, R-PLAT, R-AGT and D1/D2 controls retained. |
| Official deadline | **Met** | R-HACK-06 and compliance document now record 2026-11-30 23:59 IST as confirmed by organizer emails. |
| Existing public repository | **Met** | Requirements/tasks/compliance record `https://github.com/mahesh-mettireddy/mandivoice`. Local workspace is not yet linked or pushed. |
| Apache 2.0 | **Met in specification** | R-SEC-09.1 and TASK-0.2 require Apache-2.0 plus separate third-party notices. |

### Remaining blockers before implementation

1. **Capacity and timing.** The corrected task table estimates 65.75 h against roughly 36 h of remaining two-session productive capacity. S0 + V1 is about 35.75 h. The task plan now explicitly says V1 may be the realistic submission scope, but the owner must accept that scope risk before implementation.
2. **V1 dependency and test readiness.** V1 now depends on the newly split `1.12a`, `2.5a`, and `3.4`. These are specified, but the implementation must keep the visitor path independent of V2 approval services and must run TC-E2E-06 at the V1 gate. No later task may be pulled into V1 silently.
3. **Environment.** Docker is not installed and the model image has not been run. S-05 must settle the health check, WSL2 memory, model handshake and `-c`/`-np` settings before claiming startup readiness.
4. **Independent validation resources.** The owner must name non-author speakers and a non-author fluent reviewer before Gate A. If none is available, the candidate language remains `working, not independently validated`, not `verified`.
5. **Repository linkage.** The public GitHub repository exists, but this local workspace is not currently a Git repository. TASK-0.2 must connect and push it before implementation claims can be evidenced.

### Reviewer implementation notes accepted into the specs
- Visitor market GET requests, ASR/TTS queues, size/duration pre-decode checks, trusted proxy configuration and physical purge are now requirements/tests.
- Contact numbers are approval-time snapshots, not read from the profile at commit; `audit_log` records only the sharing event.
- A deterministic market-price path is required when ASR is ready but the LLM is still loading.
- Candidate-language TTS is P0 and belongs in the startup model manager, not a later Target tier.
- `README`, `DECISIONS`, `HACKATHON_COMPLIANCE` and this report may still contain historical review language; the authoritative files are the v1.3 specs and tasks. Historical findings are retained here to preserve review provenance.

**Final EGM verdict:** specification-complete enough to begin S0, but not a clean implementation-readiness pass. Start only after the owner accepts the capacity risk and supplies the independent validation names. Do not claim the product is implemented or voice-validated before the gates pass.
