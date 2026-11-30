# Hackathon Compliance

Authority: the requirements in `.kiro/specs/voice-to-deal/requirements.md` §15 and the organizer's round rules. This file is a checklist plus a claims register. Status as of 2026-11-30: the application is implemented and was run from a fresh clone with Docker Compose. An independent acceptance audit on 2026-11-30 scored it 65/100 and found Hindi and Telugu microphone input unusable; fixes and what each was verified by are in `docs/reviews/ACCEPTANCE_AUDIT.md`. Claims below are limited to what was run.

## 1. Discrepancies and unknowns to resolve first
1. **Deadline: resolved.** The official cutoff is 2026-11-30 23:59 IST, confirmed by organizer emails (owner statement, 2026-11-29). The public page `https://hackos.scaler.com/wispr` showed "27–29 Nov" for Round 2; the emails take precedence.
2. **Theme naming.** The public page lists track "04 Small business". Your brief says "Livelihoods and Small Business". Confirm which Round 2 problem statement text applies and that Voice-to-Deal matches it.
3. **Docker Compose starter template.** I could not find a public organizer template. If you received one, add it to the repo and align `docker-compose.yml` (R-PLAT-01.4); the exposed port may differ from 8000.
4. **Docker:** Docker Desktop 29.9.3 is installed on the dev machine and the stack was built and run there (2026-11-30).
5. **Repository and licence: resolved.** Public repo `https://github.com/mahesh-mettireddy/mandivoice` exists (public, empty when checked 2026-11-29). Licence: Apache-2.0; third-party model, dataset and data licences are preserved in `NOTICE`/`THIRD_PARTY_NOTICES.md` and are not relicensed. Team members are still unknown.
6. **Voice-first release gate (R-LANG-04):** at least one language must be validated end to end (microphone, model-chosen tool, spoken reply) before submission. Status: English met on earlier builds with synthetic microphone audio (TEST_PLAN, English voice rows). On the final build a clear price question uses the direct path (ADR-024), and a voice phrase that reaches the model was not re-run. No real human speaker test is recorded.

## 2. Requirement checklist
| # | Requirement (brief §3) | Plan | Task | Status |
|---|---|---|---|---|
| 1 | One complete working voice-first workflow | Voice-to-Deal | 5.1 | Ran end to end in Docker with the real model (text input, te/hi) and a synthetic English voice round trip. Human-speech validation not done. |
| 2 | Public GitHub repository | existing public repo `https://github.com/mahesh-mettireddy/mandivoice`; link and push this workspace | 0.2, 5.6 | done: repo is linked and pushed |
| 3 | ≥ ~300 lines original code written during the hackathon | commit history in the window | 5.6 | The independent audit counted 5,240 nonblank source lines across 65 tracked application files, committed 29-30 November 2026 (`docs/FINAL_QA_AUDIT.md`). |
| 4 | Follow organizer Docker Compose template if provided | align when available | S-05 | No organizer template was received. Root `docker-compose.yml` with two services is used. |
| 5 | Root-level `docker-compose.yml` | in repo root | S-05 | done |
| 6 | Fresh-clone `docker compose up` | clean-machine test | 5.2 | Verified 2026-11-30 on the dev machine (fresh clone, new volumes): built, models downloaded and checked, healthy, two-user trade committed. Not tested on a second machine. |
| 7 | Exposed port shows the actual app | SPA served by `app` | S-05 | Verified: http://localhost:8000 served the SPA and API from the compose stack, both containers healthy. |
| 8 | No mandatory API key, `.env`, or manual configuration | defaults; optional keys only | 2.1 | Verified: stack started with no `.env`; models downloaded by the app with hash checks. |
| 9 | `.env.example` for optional configuration | file with optional vars | 5.6 | done |
| 10 | YouTube video ≤ 3 min (public or unlisted) | screen + mic recording of the real app | 5.7 | owner action: script in `docs/DEMO_SCRIPT.md` |
| 11 | Text-readable PDF deck: problem, solution, market, dependencies, go-to-market | export with selectable text | 5.7 | done: `docs/deck/MandiVoice_pitch_deck.pdf` (9 pages, text extracts with pypdf). Source `docs/deck/deck.html`. |
| 12 | Public deployment (optional) | P2 | 5.10 | not planned unless time allows |
| 13 | Use Wispr Flow for voice-driven development | keep evidence: dated screenshots or Flow history for requirement and coding prompts | all | **your action; not verifiable by this specification** |
| 14 | Claims match verified implementation | claims register §3 | 5.6, 5.7 | rule defined |

Direct Wispr Flow API integration is not required and is not planned. Wispr Flow dictation can type into the app's text box (R-VOICE-04); that path is untested.

## 3. Claims register
Rule: a claim may appear in README, deck or video only when its row says `verified` with evidence (test id and run date, or measurement). Until then use the "safe wording" or omit it.

| Claim | Needed evidence | Status | Safe wording until verified |
|---|---|---|---|
| Voice-first agent that completes a trade between two users | TC-E2E-01 run record | Partly verified 2026-11-30: two-user trade committed in Docker through the agent with typed input (te/hi). Voice input verified only with synthetic English audio. | "Completes a two-user trade through the agent; voice input demonstrated in English with synthetic audio, not yet validated with human speakers." |
| Uses real Agmarknet prices | TC-DATA-09, provenance shown in UI | Verified 2026-11-30: live rows from `api.dharun.dev` (tomato, Hyderabad, 3 markets, 18 Rs/kg, report date 2026-11-29); snapshot of 5,704 rows imported. | "Reads Agmarknet data through a public mirror, with source and date on every card." |
| No mock data | TC-ZMD-01..05 | Verified by design and tests: fixtures only under `backend/tests/`; the app starts with an empty marketplace (2026-11-30 runs) | – |
| Works offline of cloud services after model download | models cached; run with network blocked | unverified | not claimed |
| Telugu / Hindi / English fully supported | R-LANG-02 evaluation | unverified | "targeted; status shown in the app" |
| 12 languages | evaluation per language | unverified | "12 languages targeted; verified count shown in the app" |
| Human approval required for every commitment | TC-AGT-06, TC-TRD-02..04, TC-TRD-15 | Verified by tests 2026-11-30 (126 passing) and the live scenario. | – |
| Exactly-once commit under concurrency | TC-TRD-06..08 | Verified by tests 2026-11-30: six simultaneous final approvals give one commit and one receipt; two trades for the last stock commit at most one (`backend/tests/test_safety.py`) | – |
| Runs on a laptop CPU, no GPU | TC-NFR-03/04 | Verified on one machine 2026-11-30 (i5-8250U, 8 GB RAM, 3.8 GB Docker VM). Timings in README Known limits | "runs on a 4-core laptop CPU; slow" |
| First-start download size and time | TC-NFR-04 | Measured 2026-11-30: about 3.6 GB of model files (including Whisper large-v3-turbo), then about 4.5 to 5 minutes to Ready on the dev machine | "about 3.6 GB of models; about 5 minutes to Ready after download" |
| Market size, farmer counts, revenue | external sources, cited in deck | not researched in this phase | do not state numbers without citations |

## 4. Licences and attributions to ship (`THIRD_PARTY_NOTICES.md`)
| Component | Licence | Obligation |
|---|---|---|
| Qwen3-1.7B (GGUF by ggml-org) | Apache-2.0 | include licence notice |
| faster-whisper (code MIT), Systran CTranslate2 model (MIT) | MIT | notice |
| llama.cpp | MIT | notice (confirm in repo licence file) |
| Indic Tiny TTS models | CC-BY-4.0 | credit model author and the AI4Bharat Rasa dataset; show in UI credits |
| Vocos vocoder weights, Matcha-TTS design, indic-numtowords | MIT | notice |
| eSpeak NG | GPL | invoked as a separate process; mention; do not link |
| Agmarknet data via data.gov.in | Government Open Data License - India | attribution text shown on cards and in credits |
| FastAPI, Pydantic, React, Vite, Tailwind, etc. | permissive (verify at lock time) | automated inventory in TC-SEC-07 |
| Elephant-Goldfish Model | Apache-2.0 | method reference only; no code copied |

## 5. Pre-submission gate (all must be yes)
- [ ] Cutoff confirmed on dashboard.
- [x] Repo public. Not done: fresh-clone `docker compose up` succeeds on a clean machine.
- [x] README states what works and what does not, with language status table.
- [ ] Every claim in README, deck and video maps to a `verified` row.
- [ ] (owner, not done at final commit) Video ≤ 3:00, public or unlisted, shows the real app.
- [x] Deck PDF text is selectable and covers the five required topics (re-exported 2026-11-30 22:03 IST, checked with pypdf).
- [ ] (owner, not done at final commit) Wispr Flow usage evidence collected.
- [x] Notices and attributions present (Bricolage Grotesque added at the final review).
