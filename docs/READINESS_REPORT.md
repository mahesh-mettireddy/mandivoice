# Readiness Report — MandiVoice Voice-to-Deal

Date: 2026-11-29. Phase: research, validation, specification. No application code written. Final corrections and one fresh-context review are recorded in `docs/reviews/EGM_REVIEW.md` §5.

## 1. Final architecture
React SPA + FastAPI + SQLite + agent + business tools in one `app` container; llama.cpp (Qwen3-1.7B Q4_K_M) in a second `llm` container. The model extracts intent and slots as schema-constrained JSON. Deterministic code validates, authorizes and executes. Gated actions need an authenticated tap bound to a content hash. Trade terms are immutable; commit needs both parties' approvals and runs once in one SQLite transaction. Every price, quantity and status in a reply comes from a template filled with stored values. See `design.md` §2–§8 and §14.

## 2. Files generated
- Kiro specs: `.kiro/specs/voice-to-deal/{requirements,design,tasks}.md`
- Steering: `.kiro/steering/{product,tech,structure,engineering-rules}.md`
- Docs: `docs/{PRD,FRD,SRD,TRD,ARCHITECTURE,DECISIONS,MODEL_EVALUATION,TEST_PLAN,HACKATHON_COMPLIANCE,READINESS_REPORT}.md`, `docs/reviews/EGM_REVIEW.md`
- Diagrams (Mermaid, in `design.md`): system, agent lifecycle, transaction sequence, three state machines, ER, deployment.

## 3. Validated technical assumptions (checked 2026-11-29; nothing was executed except HTTP checks)
- Qwen3-1.7B Q4_K_M, faster-whisper-small, and all Indic Tiny TTS repos are anonymous, ungated and permissively licensed; pinned-revision files answer HTTP 200; SHA-256 values recorded.
- `api.dharun.dev/v1/mandi` works without a key: 11 Telangana tomato rows for 2026-11-29, schema and licence confirmed. The official data.gov.in API returns 400 without a key.
- The llama.cpp image tag `server-v1.1.0` exists on GHCR with amd64 and arm64 manifests and a pinned digest.
- Whisper language tokens exist for all 12 target languages (tokens, not accuracy).
- Indic Tiny TTS covers 11 of the 12 languages; **Urdu has no model**. The Telugu model skips currency, decimals and Latin text.
- Browser microphone needs HTTPS or localhost.

## 4. Unresolved risks
1. **Capacity.** The corrected vertical-slice plan estimates about 65.75 h against roughly 36 h of remaining productive capacity across two sessions. S0 + V1 alone is about 35.75 h. The realistic minimum submission is the validated visitor voice market slice, with later slices attempted only if the measured pace allows.
2. **Docker is not installed** on this machine, and nothing in the stack has been run.
3. **Candidate language quality and independent validation.** English, then Hindi, then Telugu are candidates. The owner must name non-author speakers and a non-author fluent reviewer. Until the real microphone → model tool → spoken response path passes, no language is `verified`.
4. **Repository linkage.** The public repository exists at `https://github.com/mahesh-mettireddy/mandivoice`, but this workspace is not currently a Git repository and has not been pushed.
5. Single third-party market-data mirror; Agmarknet equal-price rows in Hyderabad need careful wording.
6. Unverified assumptions in `design.md` §17 (image internals, grammar conversion, PyAV decoding, TTS module collision, memory).
7. Visitor CPU abuse, Docker NAT rate limits, and contact-number privacy require implementation tests in TC-SEC-12, TC-AUTH-12 and TC-TRD-19.

## 5. EGM review findings
One round, six reviewers, same model family, limits listed in `docs/reviews/EGM_REVIEW.md`. Blockers found and fixed: unreachable terms-change path, draft change after approval card, counterparty text in the prompt, scope far over budget (reduced, not eliminated). One reviewer claim was contested with evidence.

## 6. Critical implementation path
S0: Docker/repo/model spikes → V1: visitor microphone, ASR, candidate TTS, visitor agent, market tool, provenance card and trace → V2: account, listing and approval → V3: matching and negotiation → V4: bilateral trade, consent snapshot, receipt and history → V5: validation, fresh clone, README, video and deck. The exact slice order and cut rules are in `tasks.md` §0.1–§0.2. Voice is not deferred behind the backend.

## 7. Hackathon compliance
Plan covers each item in `docs/HACKATHON_COMPLIANCE.md`. The official deadline is 2026-11-30 23:59 IST, the public repo is `https://github.com/mahesh-mettireddy/mandivoice`, and Apache-2.0 is selected. Nothing is implemented or verified yet. Open implementation actions: install Docker, link and push the local workspace, check the organizer template, collect Wispr Flow evidence, name independent speakers/reviewers, run the voice release gate, produce the video and deck.

## 8. Go / no-go
**Go for specification-complete S0 and the V1 voice-first slice, conditional on the owner accepting the capacity risk.** The plan now makes the visitor voice market workflow the first release gate and keeps the agent workflow ahead of breadth.
- The full bilateral Voice-to-Deal workflow remains the target, but it is not honestly guaranteed within the remaining effort estimate.
- At least one language must pass real microphone input → dynamic model-selected tool → spoken reply before submission; otherwise the project must report the failure and must not claim validated voice-first capability.
- Start with `TASK-0.1` after the owner confirms the remaining capacity risk and names independent language evaluators. This is implementation-ready at the specification level; no application implementation has begun.
