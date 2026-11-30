# MandiVoice — Voice-to-Deal: Requirements

**Status:** v1.3 (v1.1 review fixes, the ten approval corrections and the final-review fixes of 2026-11-29; see §17 and `docs/reviews/EGM_REVIEW.md`). Authoritative. Supporting documents in `docs/` reference this file and must not contradict it.
**Last updated:** 2026-11-29 (research verified on that date; see `docs/MODEL_EVALUATION.md`).
**Scope:** One complete voice-first workflow, "Voice-to-Deal": price discovery → listing / purchase requirement → matching → negotiation → bilateral approval → committed trade → receipt → history.

## 0. Conventions

- **IDs.** Requirement `R-<AREA>-<NN>`. Acceptance criteria `R-<AREA>-<NN>.<k>`. Test cases `TC-…` are in `docs/TEST_PLAN.md`. Tasks are in `tasks.md` (`TASK-<phase>.<n>`, spikes `TASK-S-<nn>`). Design sections are in `design.md`.
- **Priority.** P0 = needed for the flagship workflow and hackathon compliance. P1 = quality and breadth. P2 = optional. **The voice-first agent workflow is never traded away for the deadline** (see R-LANG-04). `tasks.md` §0.1 orders work as vertical slices so that every completed slice is a working voice-first product; breadth is what gets cut.
- **EARS.** `WHEN <event> THE SYSTEM SHALL …`, `WHILE <state> …`, `IF <condition> THEN …`, `WHERE <feature enabled> …`, or the ubiquitous form `THE SYSTEM SHALL …`.
- **Targets vs results.** Numeric thresholds are *targets set before measurement*. No result is claimed anywhere in the specification set. Results are recorded only in `docs/MODEL_EVALUATION.md` and `docs/TEST_PLAN.md` after a run.
- **Glossary.**
  - *Agmarknet*: the Government of India agricultural marketing portal whose daily mandi (wholesale market) prices are published on data.gov.in.
  - *Mandi*: a physical agricultural market. *Quintal*: 100 kg. *Modal price*: the price at which most trades were reported. *Paise*: 1/100 rupee. *IST*: Asia/Kolkata time.
  - *Listing*: a seller's published offer to sell a quantity of a commodity. *Requirement*: a buyer's published need.
  - *Offer*: a versioned price/quantity proposal from one user to another about one listing. *Bid*: the price a buyer states in an offer or a requirement's maximum price.
  - *Trade*: an agreement candidate with immutable terms awaiting approvals, then committed. *Terms*: commodity, variety, quantity, unit price, total, parties, listing, offer and delivery clause. *Terms hash*: SHA-256 of the canonical JSON of the terms (excluding the trade id).
  - *Gated action*: an action executed only after the acting user's explicit authenticated approval tap.
  - *Reference price*: a price reported to Agmarknet by a market. It is not an offer from any buyer.
  - *Provider*: a replaceable component behind an interface (market data, ASR, TTS, LLM). *ASR*: speech recognition. *TTS*: speech synthesis. *LLM*: the local language model.
  - *StateGuard*, *Validator*, *Evaluator*, *Composer*: deterministic agent components defined in `design.md` §4.

---

## 1. Platform and deployment (R-PLAT)

### R-PLAT-01 — Keyless fresh-clone startup (P0)
- R-PLAT-01.1 WHEN a user runs `docker compose up` in a fresh clone with network access and no `.env` file, THE SYSTEM SHALL start all services and serve the application UI on the published host port with no manual configuration.
- R-PLAT-01.2 THE SYSTEM SHALL NOT require any API key, account, token or `.env` variable for the default workflow.
- R-PLAT-01.3 THE repository SHALL contain `docker-compose.yml` at its root and an `.env.example` that documents optional variables only.
- R-PLAT-01.4 WHERE the organizer provides a Docker Compose starter template, THE `docker-compose.yml` SHALL follow its structure, service naming and exposed-port convention.

### R-PLAT-02 — At most two running containers (P0)
- R-PLAT-02.1 THE SYSTEM SHALL run as at most two containers: `app` (React build + FastAPI + voice + agent + tools + SQLite) and `llm` (llama.cpp server).
- R-PLAT-02.2 THE SYSTEM SHALL NOT introduce a separate database server, cache server, message broker, vector database, orchestrator or additional MCP server.
- R-PLAT-02.3 THE `app` container SHALL run a single server process (`--workers 1`), because rate limits and the LLM semaphore are in-process.

### R-PLAT-03 — Progressive readiness (P0)
- R-PLAT-03.1 WHILE any model is downloading or loading, THE `app` container SHALL serve the UI shell and the market-data features that do not need a model.
- R-PLAT-03.2 THE SYSTEM SHALL expose `GET /api/readiness` returning, for each of `llm`, `asr`, `tts[<lang>]`, `market`, `db`, one of `not_started | downloading | loading | ready | failed | disabled`, with progress where known and a human-readable failure reason.
- R-PLAT-03.3 IF the LLM is not `ready`, THEN THE SYSTEM SHALL keep non-agent features (market lookup, form-style cards, approvals, history) usable and SHALL tell the user that voice assistance is still preparing.

### R-PLAT-04 — Model acquisition (P0)
- R-PLAT-04.1 THE SYSTEM SHALL download models anonymously (no token) from revisions pinned by commit SHA in `models.lock.json`.
- R-PLAT-04.2 WHEN a model file is downloaded by the `app` container, THE SYSTEM SHALL verify its SHA-256 against `models.lock.json` before marking it `ready`.
- R-PLAT-04.3 WHEN a download fails, THE SYSTEM SHALL retry with exponential backoff at most 3 times, then set the state to `failed` with the reason and expose a user-triggered retry.
- R-PLAT-04.4 THE SYSTEM SHALL cache downloaded models on named volumes so that a restart does not download them again.
- R-PLAT-04.5 THE SYSTEM SHALL download the LLM and ASR models at startup (in that order) and, after them, the TTS model of the validated candidate language (`TTS_PRELOAD`, default `en`). All other TTS languages SHALL download only on first need or explicit request.

### R-PLAT-05 — Persistence, initialization and recovery (P0)
- R-PLAT-05.1 WHEN the `app` container starts with an empty data volume, THE SYSTEM SHALL create and migrate the SQLite databases automatically using versioned migrations.
- R-PLAT-05.2 WHEN containers restart, THE SYSTEM SHALL preserve users, listings, requirements, offers, trades, approvals, receipts, audit records and agent state.
- R-PLAT-05.3 IF an agent turn was in progress at shutdown, THEN THE SYSTEM SHALL mark it `interrupted` on restart and SHALL NOT replay any business side effect.
- R-PLAT-05.4 THE SYSTEM SHALL store timestamps as fixed-width UTC strings (`YYYY-MM-DDTHH:MM:SS.sssZ`) and SHALL use SQLite `synchronous=FULL` for `app.db`, so that a committed trade survives a host crash.

### R-PLAT-06 — Health checks and failure handling (P0)
- R-PLAT-06.1 THE `app` and `llm` containers SHALL define working health checks, validated against the pinned image in TASK-S-05.
- R-PLAT-06.2 THE `app` container SHALL NOT wait for `llm` health before starting, and `llm` SHALL restart on failure.
- R-PLAT-06.3 IF an external data provider or model is unavailable, THEN THE SYSTEM SHALL report the specific failure to the user in their language and SHALL continue to serve unaffected features.

### R-PLAT-07 — Hardware envelope (P0)
- R-PLAT-07.1 THE SYSTEM SHALL target CPU-only operation on amd64 and SHALL NOT require a GPU. arm64 is a P1 target and SHALL NOT be claimed until run.
- R-PLAT-07.2 THE documentation SHALL state network, disk and memory requirements, marking each as *measured* (with method, machine and date) or *estimated*.

---

## 2. Market data (R-DATA)

### R-DATA-01 — Provider chain (P0)
- R-DATA-01.1 THE SYSTEM SHALL resolve market data in this order: (1) the keyless Agmarknet mirror `api.dharun.dev`; (2) the local observation cache; (3) the bundled dated snapshot, which is imported into the observation cache tagged `snapshot` at first start; (4) an explicit "data unavailable" result. WHERE `DATA_GOV_IN_API_KEY` is configured (P2), THE official data.gov.in API SHALL be tried before (1).
- R-DATA-01.2 WHEN a provider fails or returns no rows, THE SYSTEM SHALL try the next provider and SHALL record which provider answered and which were tried.
- R-DATA-01.3 THE SYSTEM SHALL NOT return invented, interpolated or randomly generated prices from any provider.
- R-DATA-01.4 THE SYSTEM SHALL cap provider response size and SHALL validate every record against the expected schema, dropping invalid records.

### R-DATA-02 — Normalization (P0)
- R-DATA-02.1 THE SYSTEM SHALL normalize each record to: commodity, variety, grade, state, district, market, observation date, retrieval timestamp, provider, source version, original unit, original min/max/modal values, and price per kilogram in integer paise.
- R-DATA-02.2 WHEN the original unit is rupees per quintal, THE SYSTEM SHALL convert to paise per kilogram by exact decimal arithmetic (1 quintal = 100 kg), round half up once, and keep the original values.
- R-DATA-02.3 IF the original unit is unknown or not convertible to mass, THEN THE SYSTEM SHALL keep the record, set `price_per_kg` to null and exclude it from recommendations.

### R-DATA-03 — Provenance and freshness (P0)
- R-DATA-03.1 THE SYSTEM SHALL return, with every market answer: source name, provider, licence, attribution text, observation date, retrieval timestamp and a freshness class (`today | recent | historical`; `recent` = within 3 calendar days in IST, inclusive).
- R-DATA-03.2 THE SYSTEM SHALL label a price as "current" only when its observation date equals the current date in Asia/Kolkata.
- R-DATA-03.3 THE UI and spoken output SHALL describe market prices as "reported market reference prices" naming the market as the source labels it (for example a mandi or a farmers' market such as a Rythu Bazar), and SHALL NOT present them as buyer offers or guarantees.

### R-DATA-04 — Caching and rate limits (P0)
- R-DATA-04.1 THE SYSTEM SHALL cache provider responses for at least the provider's advertised cache lifetime (30 minutes for `api.dharun.dev`) and SHALL store every genuine fetched record in the observation cache with provenance.
- R-DATA-04.2 WHEN a provider returns HTTP 429 or a `Retry-After` header, THE SYSTEM SHALL back off and use the next provider.
- R-DATA-04.3 THE SYSTEM SHALL keep within the provider's published rate limit (600 units per minute per address for `api.dharun.dev` without a key).

### R-DATA-05 — Unavailable data (P0)
- R-DATA-05.1 IF no provider can supply records for a query, THEN THE SYSTEM SHALL say so, state which sources were tried, and SHALL NOT produce a price.
- R-DATA-05.2 IF records exist for the commodity but not for the requested district, THEN THE SYSTEM SHALL say which geography the shown records cover.

### R-DATA-06 — Bundled snapshot (P0 as fallback)
- R-DATA-06.1 THE bundled snapshot SHALL be produced by `scripts/build_snapshot.py` from the real provider API, SHALL carry its observation date range, retrieval timestamp and licence, and SHALL be committed together with its attribution and a SHA-256 manifest.
- R-DATA-06.2 THE SYSTEM SHALL label every record served from the snapshot `historical` unless its observation date is today.
- R-DATA-06.3 THE snapshot SHALL NOT contain hand-written or edited values.

### R-DATA-07 — Price recommendation (P0)
- R-DATA-07.1 THE SYSTEM SHALL compute a suggested asking price deterministically: the median modal price per kilogram over *distinct markets* (not rows) in the narrowest geography (district, then metro group from `geography.yaml`, then state, then national) that has at least 3 distinct reporting markets with an observation date within the last 3 days. WHERE a market reports several varieties or grades, THE SYSTEM SHALL use the row matching the requested variety or, if none, the median over that market's rows.
- R-DATA-07.2 THE recommendation SHALL include the min/median/max, the number of distinct markets, the geography used, the observation dates, the per-market list, and the note that market reference prices may differ from farm-gate prices.
- R-DATA-07.3 IF no geography qualifies, THEN THE SYSTEM SHALL return no suggested price and SHALL show the available records and their dates.
- R-DATA-07.4 IF every contributing record has min = max = modal, THEN THE SYSTEM SHALL state that the markets report a single identical price and SHALL NOT present a spread.
- R-DATA-07.5 THE language model SHALL NOT compute, adjust or invent any price. It may only cite values returned by tools.

### R-DATA-08 — Commodity search (P0)
- R-DATA-08.1 THE SYSTEM SHALL resolve spoken or typed commodity names (in the user's language and English) to canonical Agmarknet commodity names using a lexicon plus SQLite FTS5 over names seen in provider data.
- R-DATA-08.2 IF resolution confidence is below the configured threshold or more than one candidate remains, THEN THE SYSTEM SHALL ask the user to choose from at most 3 candidates.
- R-DATA-08.3 THE lexicon of names SHALL be a language resource, not commercial data, and SHALL be versioned in `backend/app/resources/lexicon/`.

### R-DATA-09 — Place resolution (P0)
- R-DATA-09.1 THE SYSTEM SHALL resolve spoken or typed state, district and place names (English, Hindi, Telugu spellings in P0) to the provider's canonical `state` and `district` values using `geography.yaml` plus the districts seen in provider data.
- R-DATA-09.2 `geography.yaml` SHALL define *metro groups* (for example Hyderabad, Ranga Reddy and Medchal Malkajgiri as one group) used by data recommendation (R-DATA-07.1) and matching (R-MKT-03.2).
- R-DATA-09.3 IF a place is ambiguous or unknown, THEN THE SYSTEM SHALL ask the user to choose a district from a list.

---

## 3. Zero mock data (R-ZMD)

### R-ZMD-01 — Empty at first start (P0)
- R-ZMD-01.1 WHEN the application starts with an empty data volume, THE SYSTEM SHALL contain zero users, listings, requirements, offers, trades and receipts.
- R-ZMD-01.2 THE application code path SHALL NOT import test fixtures, random generators for commercial values, or fake-data libraries.

### R-ZMD-02 — Empty marketplace is normal (P0)
- R-ZMD-02.1 IF a buyer or seller search returns no matches, THEN THE SYSTEM SHALL say that no matching counterparties exist yet (distinguishing "only your own postings match" from "none"), and SHALL offer to publish a listing or a purchase requirement.
- R-ZMD-02.2 THE SYSTEM SHALL NOT present an empty result as an error state.

### R-ZMD-03 — No scripted or simulated behavior (P0)
- R-ZMD-03.1 EVERY tool execution shown in the UI SHALL correspond to a real function call recorded in `tool_executions`.
- R-ZMD-03.2 THE SYSTEM SHALL NOT contain canned agent replies keyed to the acceptance scenario text.
- R-ZMD-03.3 THE SYSTEM SHALL NOT display analytics, counters or "activity" not derived from stored records.
- R-ZMD-03.4 Localized message templates populated from tool results are permitted because they render real data, and SHALL be documented as such in `design.md` §9.

---

## 4. Authentication, privacy and isolation (R-AUTH)

### R-AUTH-01 — Registration (P0)
- R-AUTH-01.1 WHEN a visitor submits a unique handle (3–30 characters from `a–z 0–9 _ -` after NFKC and case folding), a display name (1–40 characters, control and bidirectional characters removed at write time), a password (8–128 characters), a preferred language and a home state/district, THE SYSTEM SHALL create the account.
- R-AUTH-01.2 THE SYSTEM SHALL NOT collect email, Aadhaar, bank details or exact address. A phone number MAY be collected only as the optional contact field of R-TRD-11 (Indian mobile format, validated, never given to the model).
- R-AUTH-01.3 ANY registered user SHALL be able to act as seller and as buyer; THE SYSTEM SHALL NOT fix a role at registration.
- R-AUTH-01.4 THE registration screen SHALL offer show/hide password and SHALL display the chosen handle prominently after success so that a helper or the user can note it.

### R-AUTH-02 — Login and sessions (P0)
- R-AUTH-02.1 THE SYSTEM SHALL hash passwords with Argon2id and a per-user salt.
- R-AUTH-02.2 THE SYSTEM SHALL issue a random 256-bit session token in an `HttpOnly`, `SameSite=Lax` cookie, store only its SHA-256, rotate the session on login, and expire sessions after 12 hours idle or 7 days absolute.
- R-AUTH-02.3 IF 5 consecutive failed logins occur for a `(handle, client IP)` pair, THEN THE SYSTEM SHALL delay further attempts for that pair for 15 minutes. THE SYSTEM SHALL apply the same behavior, message and timing (a dummy password verification) to unknown handles, and SHALL NOT lock the handle for other clients.
- R-AUTH-02.4 THE SYSTEM SHALL NOT accept passwords or approvals spoken by voice.
- R-AUTH-02.5 WHEN a second user logs in within the same browser profile, THE new session SHALL replace the cookie of the first, and THE login screen SHALL remember the last handle (not the password).

### R-AUTH-03 — Visitor access (P0)
- R-AUTH-03.1 WHERE the caller is not authenticated, THE SYSTEM SHALL allow market intelligence by screen, by `GET /api/market/*`, **and by voice**: `POST /api/voice/transcribe` and `POST /api/agent/turn` in *visitor mode* (R-AGT-01.3).
- R-AUTH-03.2 WHERE the caller is not authenticated, THE SYSTEM SHALL reject every mutation other than the visitor voice endpoints, and every access to listings, requirements, offers, trades, history, profile or contact data, with HTTP 401, and visitor-mode agent turns SHALL be unable to call any tool except `get_market_prices` and `search_markets`.
- R-AUTH-03.3 Visitor market, voice, speech and agent requests SHALL be rate-limited per IP and per anonymous visitor cookie (R-SEC-03.2), and visitor conversations SHALL NOT be linked to any account. THE visitor identity is a random `HttpOnly; SameSite=Lax` cookie with no personal data; the IP limit is the hard limit.

### R-AUTH-04 — User-level isolation (P0)
- R-AUTH-04.1 EVERY database read and write of user-owned rows SHALL be scoped by the authenticated `user_id` taken from the session, never from client or model input. THE SYSTEM SHALL verify that a supplied `conversation_id` belongs to the caller.
- R-AUTH-04.2 THE counterparty SHALL see only: handle, display name, district, state, and the terms of the shared listing, offer or trade.
- R-AUTH-04.3 THE SYSTEM SHALL answer a request for another user's private row with the same 404 as for a non-existent row.
- R-AUTH-04.4 THE SYSTEM SHALL include an automated test asserting that user B cannot read or modify user A's private rows through any endpoint or tool.

### R-AUTH-05 — Web request protection (P0)
- R-AUTH-05.1 THE SYSTEM SHALL require a CSRF header (`X-CSRF-Token` bound to the session) on every authenticated state-changing request.
- R-AUTH-05.2 THE SYSTEM SHALL check the `Origin` header against the configured public origin on every `POST`/`PATCH`/`DELETE`, including login and registration, and SHALL validate the `Host` header against an allowlist (`localhost`, `127.0.0.1`, `PUBLIC_BASE_URL` host).
- R-AUTH-05.3 THE SYSTEM SHALL serve the SPA and API from the same origin and SHALL NOT enable permissive CORS.

---

## 5. Voice (R-VOICE)

### R-VOICE-01 — Microphone capture (P0)
- R-VOICE-01.1 WHEN the user presses and holds, or taps to toggle, the microphone control, THE UI SHALL capture audio with `getUserMedia` and `MediaRecorder` and show a listening state.
- R-VOICE-01.2 IF the page is not a secure context (HTTPS or localhost) or permission is denied, THEN THE UI SHALL explain the cause in the user's language and offer text/dictation input.
- R-VOICE-01.3 THE UI SHALL limit a recording to 30 seconds.
- R-VOICE-01.4 THE documentation SHALL state that voice input is validated on desktop Chrome at `http://localhost` (and on any other browser/device only after it is tested over HTTPS), and SHALL NOT claim mobile voice until a phone has been tested.

### R-VOICE-02 — Speech recognition (P0)
- R-VOICE-02.1 THE `app` container SHALL expose `POST /api/voice/transcribe` accepting `audio/webm`, `audio/ogg`, `audio/mp4` and `audio/wav` up to 5 MB, and SHALL decode them without requiring a system `ffmpeg` binary where possible.
- R-VOICE-02.2 THE SYSTEM SHALL transcribe with faster-whisper Small (CPU, INT8) using the UI-selected language as `language`, and SHALL fall back to Whisper Base only when the Small model fails to load.
- R-VOICE-02.3 THE SYSTEM SHALL bias decoding with a short domain prompt of commodity and unit words for the selected language.
- R-VOICE-02.4 THE SYSTEM SHALL check that at least 60 % of the letters of the transcript belong to the expected script blocks for the language (Latin for English). IF not, THEN THE SYSTEM SHALL not act on it, SHALL keep the text visible and editable, and SHALL offer text input (not an endless "please repeat" loop).
- R-VOICE-02.5 THE ASR SHALL sit behind an `AsrProvider` interface so that a different model can replace it without changing callers.
- R-VOICE-02.8 WHERE the ASR is ready and the LLM is not, THE UI SHALL still enable the microphone and THE SYSTEM SHALL answer simple price questions through a deterministic path (number, commodity and place extraction then `get_market_prices`) and say that the assistant is still preparing.
- R-VOICE-02.9 Clear, standalone market-price questions with a resolved crop MAY use the existing read-only market tool directly. Ambiguous questions and active deal follow-ups continue through the planner.
- R-VOICE-02.10 Talk MAY show live planning and tool activity. Tool activity is emitted only when the validated tool begins or finishes, and contains no arguments or model prompts.
- R-VOICE-02.7 `POST /api/voice/transcribe` and `POST /api/messages/{id}/speech` SHALL be available to visitors under the limits of R-SEC-03.2.
- R-VOICE-02.6 IF ASR average log-probability is below a configured threshold, THEN THE UI SHALL mark every number in the transcript as "please confirm".

### R-VOICE-03 — Transcript confirmation (P0)
- R-VOICE-03.1 THE UI SHALL show the transcript before or alongside the agent's action and SHALL let the user edit it and resend.
- R-VOICE-03.2 WHEN a transcript contains quantities, prices or units, THE UI SHALL highlight the interpreted values on the resulting card so the user can correct them by tap or voice.

### R-VOICE-04 — Text and dictation input (P0)
- R-VOICE-04.1 THE UI SHALL provide a text box equivalent to voice input. Text produced by OS dictation or Wispr Flow typed into that box SHALL be handled identically to a transcript.

### R-VOICE-05 — Speech synthesis (P0 for at least one validated language; P1 for the rest)
- R-VOICE-05.1 THE SYSTEM SHALL synthesize speech server-side with Indic Tiny TTS (ONNX Runtime, CPU) for languages that have a model, using the revision pinned in `models.lock.json`. Spoken output of agent replies is **mandatory** for every language the product marks `verified` (R-LANG-04).
- R-VOICE-05.2 WHERE no neural model exists for a language (Urdu), THE SYSTEM SHALL use eSpeak NG (P2) and SHALL label the voice "basic".
- R-VOICE-05.3 THE SYSTEM SHALL convert response text to *speech text* before synthesis: script-conformant, currency and decimals written as words, units written as words, Latin letters transliterated or removed for Indic voices. Party names SHALL be spoken by handle or omitted from numeric assertions.
- R-VOICE-05.4 IF neural TTS for the language is not `ready` or not built, THEN THE UI SHALL show the text response and MAY use the browser speech synthesis voice for that language if one exists, and SHALL say when speech is unavailable.
- R-VOICE-05.5 THE user SHALL be able to stop and replay any spoken response. WHEN a screen reader is detected as active, THE app's own speech SHALL start only on explicit user request.

### R-VOICE-06 — Audio privacy (P0)
- R-VOICE-06.1 THE SYSTEM SHALL delete uploaded audio after transcription and SHALL NOT write audio to logs, the database or the cache by default.
- R-VOICE-06.2 WHERE the developer enables `MANDIVOICE_KEEP_AUDIO=1` for debugging, THE SYSTEM SHALL show a persistent indicator in the UI.

---

## 6. Languages (R-LANG)

### R-LANG-01 — Language registry and honest status (P0)
- R-LANG-01.1 THE SYSTEM SHALL define the 12 target languages (English, Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Assamese, Urdu) in `backend/app/resources/languages.yaml` with ISO code, script, ASR code, TTS model id, number lexicon id and UI catalog id.
- R-LANG-01.2 EACH language SHALL have a status in `backend/app/resources/language_status.json`: `verified`, `experimental` or `unavailable`.
- R-LANG-01.3 A language SHALL be set to `verified` only by a recorded evaluation run that meets R-LANG-02 for that language.
- R-LANG-01.4 THE UI SHALL show the status next to each language, and all documentation and demo claims SHALL use the same status.
- R-LANG-01.5 (P2) THE registry design SHALL allow adding further scheduled Indian languages by configuration plus resources.

### R-LANG-04 — Mandatory validated voice-first language (P0, release gate)
- R-LANG-04.1 AT LEAST ONE language SHALL be `verified` end to end before submission: real microphone input (ASR), dynamic agent tool execution chosen by the model through the validator, and spoken output (neural TTS) of the reply, on both the visitor market flow and the signed-in flow.
- R-LANG-04.2 THE order of candidates is English, then Hindi, then Telugu; the first to meet R-LANG-02 on the evidence of TASK-S-02, S-01, S-04 and TASK-5.3 is the validated language. The others stay `experimental` until they pass.
- R-LANG-04.3 THE submission SHALL claim voice capability only for languages whose status is `verified`, and SHALL list the remaining 11 target languages as targets with their true status.
- R-LANG-04.4 IF no language passes technically (R-LANG-04.1), THEN the failure and the fallback decision SHALL be reported to the owner immediately; the product SHALL NOT claim voice capability that was not demonstrated.
- R-LANG-04.5 "Independently validated" means the evaluation speakers and the reviewer of spoken output are not the code author, and are named with dates. WHERE no independent speaker or reviewer is available, THE features MAY ship labelled "working, not independently validated" and the word *verified* SHALL NOT be used.
- R-LANG-04.6 A first evaluation on the delivered flows SHALL run at Gate V1 (visitor price query, corrections, spoken reply); the full R-LANG-02 set applies to the flows delivered at submission time, and `verified` is scoped to those flows.

### R-LANG-02 — Verification criteria (targets; P0 evaluation for the candidate order of R-LANG-04)
A language is `verified` only if, on its evaluation set (≥ 12 recorded utterances by real speakers, including ≥ 4 spoken corrections, covering the flows delivered at that time: always price query; listing, requirement, offer, counter and history once built), all of the following are met. The report SHALL give counts as well as percentages and SHALL state that small samples give wide uncertainty.
- R-LANG-02.1 Quantity and unit extracted exactly in ≥ 90 % of utterances.
- R-LANG-02.2 Commodity resolved to the correct canonical name in ≥ 90 % of utterances.
- R-LANG-02.3 Correct first tool selected in ≥ 85 % of utterances.
- R-LANG-02.4 At least 3 of the 4 spoken corrections applied correctly.
- R-LANG-02.5 Spoken (synthesized) output judged intelligible, with correct numbers, by a fluent speaker; reviewer name and date recorded. A language without working spoken output cannot be `verified`.
- R-LANG-02.6 UI labels and message templates for the language reviewed by a fluent speaker; reviewer name and date recorded.

### R-LANG-03 — Language handling (P0)
- R-LANG-03.1 THE SYSTEM SHALL store a preferred language per user and allow switching per turn.
- R-LANG-03.2 THE SYSTEM SHALL extract numbers and units with a deterministic per-language lexicon (digits and number words for en/hi/te in P0, including Telugu agglutinated unit forms and Hindi half/quarter forms) before and after the LLM call.
- R-LANG-03.3 WHERE a language has no UI catalog, THE UI SHALL fall back to English labels and SHALL say so.
- R-LANG-03.4 THE SYSTEM SHALL NOT describe an `experimental` language as fully operational.
- R-LANG-03.5 WHILE a language is `experimental`, THE UI SHALL show a localized one-line notice ("check numbers carefully; typing is available"), SHALL mark all extracted numbers "please confirm", and SHALL still run the same workflow.
- R-LANG-03.6 WHEN the agent fails to plan twice in a row in one conversation, THE UI SHALL present the matching form-style card (listing, requirement or offer) instead of another question.

---

## 7. Agent harness (R-AGT)

### R-AGT-01 — One governed agent per authenticated session, bounded (P0)
- R-AGT-01.1 THE SYSTEM SHALL run one agent graph per conversation, bound to one authenticated user or to a visitor.
- R-AGT-01.3 WHERE the caller is a visitor, THE agent SHALL run in *visitor mode*: only `get_market_prices`, `search_markets`, `ask` and `respond` are legal, conversations are ephemeral (not tied to a user; rows in conversations, messages and tool_executions are deleted by a purge at startup and hourly once older than 24 hours), and at most one LLM slot is available to visitors so that authenticated users are not starved.
- R-AGT-01.2 THE agent SHALL perform at most 5 executed tool calls per user turn and at most 60 seconds of wall-clock time per turn (both configurable). Planner retries and ask/respond actions do not count as tool calls but count toward wall-clock time. IF a limit is hit, THEN THE SYSTEM SHALL stop, say so, and keep all completed results.

### R-AGT-02 — Structured planning (P0)
- R-AGT-02.1 THE LLM SHALL produce each planning step as JSON constrained by a JSON schema (llama.cpp `json_schema`) built from the tools allowed for the current workflow state. IF `anyOf` grammar conversion fails in TASK-S-01, THEN a flat schema (tool name enum plus an arguments object validated in Python) SHALL be used.
- R-AGT-02.2 IF the output fails Pydantic validation, THEN THE SYSTEM SHALL retry once with the validation error and, if it fails again, ask the user a clarifying question instead of acting.
- R-AGT-02.3 THE LLM SHALL run with thinking disabled, temperature 0 and `cache_prompt` false for planning calls. THE SYSTEM SHALL NOT assume bit-exact reproducibility.

### R-AGT-03 — Context assembly (P0)
- R-AGT-03.0 A follow-up without a new explicit crop retains the grounded crop. Explicit corrections and seller-discovery requests do not create buying needs or approval cards. The planner may use bounded, structured conversation state.
- R-AGT-03.1 THE SYSTEM SHALL build the model context from: system policy, allowed tool catalog, the caller's language and district, the last 6 own messages, the caller's own current drafts and pending actions, and compact results of this turn's tools, each rendered through a per-tool *ModelView* allowlist of fields.
- R-AGT-03.2 THE SYSTEM SHALL read business facts from tables, never from a conversational summary.
- R-AGT-03.4 THE model SHALL receive the caller's *own* current utterance (and last 6 own messages) after sanitization (control and bidirectional characters stripped, length-capped, NFKC-normalized) as **untrusted input** inside a delimited data field; nothing in it can change policy, tools or authorization (R-SEC-01.1). THE model SHALL NOT receive counterparty free text, secrets, passwords, tokens, contact numbers or other private data.
- R-AGT-03.3 A ModelView SHALL contain only identifiers, enums, numbers, dates and canonical commodity/district names that pass a charset (`[A-Za-z0-9 ()/,.-]`) and length (≤ 60) check. EVERY argument of a tool call SHALL be resolved to a canonical value or validated enum/number before it is used (including `state`, `district`, `market`, `date`, `limit` of market tools), and the caller's own earlier messages SHALL be treated as untrusted text. It SHALL NOT contain display names, handles, variety strings, notes, market names or any other user-typed or provider-supplied free text (see R-SEC-01).

### R-AGT-04 — Dynamic tool selection (P0)
- R-AGT-04.1 THE LLM SHALL choose the next action (a tool, `ask` or `respond`) from the allowlist for the caller's workflow state (`StateGuard`).
- R-AGT-04.2 THE system SHALL NOT expose tools outside that list to the model.
- R-AGT-04.3 WHERE several workflow-state rows apply, THE `StateGuard` SHALL offer the union of their tools.
- R-AGT-04.4 A newly registered user with no listings, requirements or match results SHALL be able to call `search_sellers` (a search needs only a commodity); only tools that need an existing id (`rank_matches`, `draft_offer`, `publish_*`, `submit_*`, `prepare_trade`) depend on prior state.

### R-AGT-05 — Deterministic validation before execution (P0)
- R-AGT-05.1 THE `Validator` SHALL, for every proposed tool call, check: tool is allowlisted; arguments satisfy the Pydantic schema; `user_id` is not model-supplied; referenced entities are owned by or visible to the user; units are convertible; numbers are *grounded*; bounds in R-MKT-01 hold.
- R-AGT-05.2 A number is grounded only if it matches a `NumberMention` of the right *role* in the transcript (a quantity must match a mention adjacent to a mass unit; a price must match a mention with a currency or "per" cue), or a stored draft value or tool result. A price without an explicit unit (per kg, per quintal) SHALL cause the agent to ask for the unit; it SHALL NOT be guessed.
- R-AGT-05.3 IF a numeric argument is not grounded, THEN THE SYSTEM SHALL ask the user to confirm the number and SHALL NOT execute.
- R-AGT-05.4 EVERY rejection SHALL be recorded in the execution trace with a stable error code.

### R-AGT-06 — Human approval interruption (P0)
- R-AGT-06.1 WHEN the agent proposes a gated tool, THE SYSTEM SHALL create a `pending_action` bound to the exact arguments **and a content hash of the referenced draft**, return an approval card, and end the turn without executing.
- R-AGT-06.2 THE SYSTEM SHALL execute a gated tool only from an authenticated `POST /api/approvals/{id}/decision` request that carries the `args_hash` shown on the card. THE decision and the execution SHALL happen in one transaction; a repeated or concurrent decision SHALL return the stored result.
- R-AGT-06.3 THE LLM SHALL NOT be able to approve, reject, or execute a pending action.
- R-AGT-06.4 WHEN a draft is changed by any route (agent, REST, other conversation), THE service layer SHALL mark every pending action referencing it `superseded`. IF a stale card is approved anyway, THEN THE SYSTEM SHALL reject with `TERMS_CHANGED` and return the current terms.
- R-AGT-06.5 Pending actions SHALL expire after 60 minutes (trades follow R-TRD-03.2).

### R-AGT-07 — Result evaluation and replanning (P0)
- R-AGT-07.1 AFTER each tool call, THE `Evaluator` SHALL classify the result as `success`, `recoverable_error`, `needs_user_input` or `fatal_error` using the tool's error code, without calling the LLM.
- R-AGT-07.2 WHEN the class is `recoverable_error`, THE agent MAY replan within the iteration bound.

### R-AGT-08 — Clarification and correction (P0)
- R-AGT-08.1 WHEN a required slot is missing, THE agent SHALL ask for exactly one slot at a time, in the user's language.
- R-AGT-08.2 WHEN the user corrects a value ("no, 600 kg"), THE agent SHALL update the draft, supersede dependent pending actions, and confirm the new value.

### R-AGT-09 — Localized responses (P0)
- R-AGT-09.1 THE SYSTEM SHALL render every statement containing a price, quantity, total, date, party name or status from a localized template filled with stored values.
- R-AGT-09.2 (P2, off by default) WHERE the LLM generates additional explanatory text, THE SYSTEM SHALL strip any digit or number word not present in the tool results and SHALL drop the sentence if any was found.

### R-AGT-10 — Execution trace (P0)
- R-AGT-10.1 THE SYSTEM SHALL persist, per tool call: tool name, validated arguments, authorization decision, result status, error code, duration, and timestamps.
- R-AGT-10.2 THE UI SHALL show an expandable trace per agent reply and SHALL NOT display model chain-of-thought.

### R-AGT-11 — State, recovery and degradation (P0)
- R-AGT-11.1 THE SYSTEM SHALL persist agent state in `checkpoints.db` (or, if TASK-S-06 selects the plain loop, in `app.db`) and SHALL keep business state only in `app.db`.
- R-AGT-11.2 IF the LLM is unavailable, THEN THE SYSTEM SHALL reply from templates that the assistant is not ready and SHALL keep all card actions working.
- R-AGT-11.3 WHEN more concurrent turns arrive than LLM slots, THE SYSTEM SHALL queue them for up to 20 seconds and then return a "busy, try again" reply.

### R-AGT-12 — No unrestricted capability (P0)
- R-AGT-12.1 THE LLM SHALL NOT have access to a shell, a Python interpreter, raw SQL, the file system, or the network. It SHALL only produce plan JSON consumed by the harness.

---

## 8. Business tools (R-TOOL)

### R-TOOL-01 — Contract-first tools (P0)
- R-TOOL-01.1 EACH tool listed in `design.md` §7 SHALL have typed Pydantic input and output models, preconditions, authorization rule, business validations, side effects, error codes and an idempotency rule, defined before implementation. The 17 tools named in the brief are retained; four (`search_markets`, `rank_matches`, `calculate_revenue`, `generate_receipt`) are thin wrappers over domain functions.
- R-TOOL-01.2 THE tool registry SHALL be the only way the agent can cause business effects.

### R-TOOL-02 — Autonomy classes (P0)
- R-TOOL-02.1 `READ` tools SHALL run autonomously.
- R-TOOL-02.2 `DRAFT` tools (private, reversible, not visible to others) SHALL run autonomously.
- R-TOOL-02.3 `GATED` tools SHALL run only after approval (R-AGT-06).
- R-TOOL-02.4 `SYSTEM` tools (`commit_trade`) SHALL NOT be in any model-visible catalog and SHALL be callable only by the approval service.

### R-TOOL-03 — Errors and idempotency (P0)
- R-TOOL-03.1 EVERY tool SHALL return either a typed result or a typed error with a stable code from the taxonomy in `design.md` §7.4.
- R-TOOL-03.2 EVERY mutating tool SHALL accept an idempotency key and SHALL return the stored result for a repeated key.
- R-TOOL-03.3 THE idempotency record SHALL be written in the same transaction as the effect. A repeated key with a different request hash SHALL fail with HTTP 409 / `CONFLICT`. REST callers supply the key in an `Idempotency-Key` header; the harness derives it from `pending_action_id`.

### R-TOOL-04 — UI parity (P0)
- R-TOOL-04.1 EVERY agent-callable tool SHALL be reachable through an authenticated REST endpoint using the same validators, so cards can be operated without the LLM.

### R-TOOL-05 — Audit (P0)
- R-TOOL-05.1 EVERY mutating tool call, approval decision (including rejections and denials) and trade state change SHALL write an append-only `audit_log` record in the same transaction as the change.

---

## 9. Marketplace: listings, requirements, matching (R-MKT)

### R-MKT-01 — Listing and requirement data and bounds (P0)
- R-MKT-01.1 A listing SHALL hold: canonical commodity, optional variety (≤ 30 characters from a restricted charset, normalized), quantity (integer grams), ask price (integer paise per kg), state, district, available-until date (default 7 days from publication), optional note (≤ 200 characters, untrusted, displayed only, never given to the model).
- R-MKT-01.2 THE SYSTEM SHALL accept quantity units `kg`, `quintal`, `tonne` and price units `per kg`, `per quintal`, `per tonne` only, convert to grams and paise per kg, and reject other units (for example dozen, piece, bag) with a message naming the supported ones.
- R-MKT-01.3 THE SYSTEM SHALL reject quantities below 1 kg or above 100,000 kg and prices that are not greater than zero or exceed ₹100,000 per kg.
- R-MKT-01.4 WHERE a reference median exists (R-DATA-07), IF a price is below 0.5× or above 2× it, THEN THE approval card SHALL show a visible price warning and require a second explicit confirm control (an `acknowledge_price_warning` field on the decision). WHERE no reference exists, THE card SHALL say "no market reference available to check this price".
- R-MKT-01.5 A requirement SHALL hold: canonical commodity, optional variety, quantity, optional maximum price per kg, state, district, needed-by date (default 7 days).

### R-MKT-02 — Publication (P0)
- R-MKT-02.1 Publishing a listing or a requirement SHALL be a gated action whose card shows all fields exactly as they will be published.
- R-MKT-02.2 A published listing or requirement SHALL be immutable except for remaining quantity and status; changing terms SHALL require closing it (`close_posting`, P0) and creating a new one.
- R-MKT-02.3 A listing or requirement SHALL expire at its available-until or needed-by date; expired postings SHALL NOT appear in searches and SHALL NOT be committable.
- R-MKT-02.4 In P0 a published requirement is visible to sellers who search buyers (P1) and is closed manually or by expiry; committing a trade does not modify requirements.

### R-MKT-03 — Search and matching (P0)
- R-MKT-03.1 `search_sellers` SHALL require authentication, return only published, unexpired, non-owned listings with remaining quantity > 0, filterable by commodity, geography and quantity. `search_buyers` (P1) SHALL do the same over requirements.
- R-MKT-03.2 `rank_matches` SHALL score deterministically on: commodity (required), variety, geography (same district > same metro group > same state > other), quantity coverage, and price compatibility, and SHALL return reason codes for each score.
- R-MKT-03.3 THE SYSTEM SHALL NOT use the LLM to score or rank matches.

### R-MKT-04 — Revenue calculation (P0)
- R-MKT-04.1 `calculate_revenue` SHALL compute total = quantity × price using integer or `Decimal` arithmetic with round-half-up to paise and SHALL add no fee, tax or transport assumptions.

### R-MKT-05 — Inventory (P0)
- R-MKT-05.1 THE SYSTEM SHALL maintain `quantity_available_g` and an append-only `inventory_ledger`; at all times `quantity_total_g + SUM(ledger.delta_g) = quantity_available_g` (ledger deltas are negative for sales).
- R-MKT-05.2 Inventory SHALL be reduced only by committing a trade (R-TRD-04). Offers and pending trades SHALL NOT reserve stock.

---

## 10. Negotiation (R-NEG)

### R-NEG-01 — Offers (P0)
- R-NEG-01.1 `draft_offer` SHALL create a private draft with suggested terms: the midpoint of the reference median (if any) and the ask price, bounded by the buyer's stated maximum; WHERE no reference exists, the suggestion SHALL be the ask price.
- R-NEG-01.2 `submit_offer` and `submit_counteroffer` SHALL be gated, and each SHALL create a new immutable offer version linked to its parent.
- R-NEG-01.3 AN offer SHALL be valid only while the listing is published and unexpired, the quantity does not exceed available inventory, and the offer has not expired (default 48 hours).
- R-NEG-01.4 A negotiation SHALL allow at most 10 offer versions.
- R-NEG-01.5 THE offerer and recipient SHALL be different users.
- R-NEG-01.6 THE recipient SHALL be able to decline an offer and THE offerer SHALL be able to withdraw an open offer, each by an authenticated tap (REST, not agent-callable); both set the offer to a terminal state visible in the timeline.
- R-NEG-01.7 Only the recipient of an offer SHALL be able to counter it or prepare a trade from it.

### R-NEG-02 — Inbox and negotiation workspace (P0)
- R-NEG-02.1 WHEN a user opens the app or polls the inbox, THE SYSTEM SHALL list incoming offers, trades awaiting that user's approval, and cancellations or declines of that user's items.
- R-NEG-02.2 THE workspace SHALL show the full offer timeline with who proposed what and when, drawn from stored offers.
- R-NEG-02.3 THE agent MAY read a spoken summary of the inbox on request.
- R-NEG-02.4 (P1) THE inbox SHALL list new published postings that match the user's own published listing or requirement, computed on load from stored records.

---

## 11. Trade, approval and receipt (R-TRD)

### R-TRD-01 — Trade proposal (P0)
- R-TRD-01.1 `prepare_trade` SHALL create a trade in `PENDING` with **immutable** terms and a `terms_hash`, and SHALL be gated; the preparing user's approval of the card SHALL count as that user's approval of that `terms_hash`.
- R-TRD-01.2 THE terms SHALL contain: listing id, offer id, seller id and handle, buyer id and handle, canonical commodity, variety, quantity (g), price (paise/kg), total (paise), currency INR, and the fixed clause "pickup and payment arranged directly by the parties; MandiVoice does not process payments". THE terms hash SHALL be computed over these terms and SHALL NOT include the trade id.
- R-TRD-01.3 A user SHALL NOT trade with themselves.
- R-TRD-01.4 THE SYSTEM SHALL allow at most one `PENDING` trade per offer.

### R-TRD-02 — Independent bilateral approval (P0)
- R-TRD-02.1 EACH of buyer and seller SHALL approve through their own authenticated session by an explicit tap on a card showing the exact terms, the counterparty's handle and display name.
- R-TRD-02.2 AN approval SHALL be recorded with `(trade_id, user_id, terms_hash)`.
- R-TRD-02.3 THE system SHALL NOT accept approval by voice, by model output, or by a request on behalf of the other party.
- R-TRD-02.4 WHEN the counterparty taps Reject, THE trade SHALL be cancelled with reason `REJECTED`.

### R-TRD-03 — Immutability, invalidation and expiry (P0)
- R-TRD-03.1 Trade terms SHALL be immutable. WHEN the recipient of an offer that has a pending trade submits a counteroffer, THE SYSTEM SHALL in one transaction cancel the pending trade with reason `TERMS_CHANGED` and create the new `OPEN` offer, so that earlier approvals can never commit anything.
- R-TRD-03.2 IF the trade is not committed within 24 hours, THEN it SHALL expire; WHEN a trade is cancelled or expires, THE originating offer SHALL return to `OPEN` if unexpired, otherwise `EXPIRED`.
- R-TRD-03.3 IF a party tries to approve with a `terms_hash` that differs from the trade's, THEN THE SYSTEM SHALL reject with `TERMS_CHANGED` and return the current terms.

### R-TRD-04 — Atomic commit (P0)
- R-TRD-04.1 WHEN both approvals exist for the trade's `terms_hash`, THE SYSTEM SHALL, in a single `BEGIN IMMEDIATE` transaction: re-verify status and expiry, re-verify both approvals, re-verify that the listing is `PUBLISHED` and unexpired, decrement inventory conditionally, append to the ledger, set the trade `COMMITTED`, create the receipt, and write audit records.
- R-TRD-04.2 IF any step fails, THEN THE SYSTEM SHALL roll back all of them.
- R-TRD-04.3 IF inventory is insufficient or the listing is no longer committable, THEN THE trade SHALL become `CANCELLED` with reason `INVENTORY_UNAVAILABLE` and both parties SHALL see it in their inbox.

### R-TRD-05 — Exactly-once (P0)
- R-TRD-05.1 REPEATED or concurrent approval and commit requests for the same trade SHALL produce exactly one committed trade, one inventory decrement and one receipt.
- R-TRD-05.2 A repeated request SHALL return the same committed result.

### R-TRD-06 — Cancellation (P0)
- R-TRD-06.1 EITHER party SHALL be able to cancel a trade before commit (agent-proposed `cancel_pending_trade` with a confirm tap, or the cancel button); THE other party SHALL see the cancellation and reason in their inbox.

### R-TRD-07 — Receipt (P0)
- R-TRD-07.1 THE receipt SHALL be created only in the commit transaction, SHALL be immutable, and SHALL contain: receipt number, trade id, commit time (IST), both parties' handle, display name and district, terms, terms hash, the consented contact numbers per R-TRD-11, and the statement that no payment was processed.
- R-TRD-07.2 `generate_receipt` SHALL return the stored receipt to a party of the trade and SHALL NOT create or change one.
- R-TRD-07.3 THE UI SHALL show the receipt as a printable page.

### R-TRD-08 — History (P0)
- R-TRD-08.1 `get_trade_history` SHALL return only trades where the caller is a party, filterable by commodity, counterparty name, date range and status.
- R-TRD-08.2 THE agent SHALL answer history questions in the user's language from stored records.

### R-TRD-09 — Accurate confirmations (P0)
- R-TRD-09.1 Spoken and written trade confirmations SHALL be rendered from the committed record via templates (R-AGT-09), and an automated test SHALL assert that the quantity, price and total in the rendered speech text round-trip to the stored values in each language whose templates exist.

### R-TRD-10 — Out of scope (P0)
- R-TRD-10.1 THE SYSTEM SHALL NOT process payments, arrange logistics or claim to create legally binding contracts, and SHALL say this on the approval card and receipt.

### R-TRD-11 — Consent-based contact sharing after bilateral approval (P0)
- R-TRD-11.1 A user MAY store an optional contact phone number (Indian mobile: 10 digits starting 6–9, optional `+91`) in their profile. It is never given to the model, never shown in listings, offers or search results, and never in the terms hash.
- R-TRD-11.2 THE approval card for a trade SHALL show the stored number and include an unticked-by-default control "Share this phone number with the other party after the trade is committed" (shown only if a number is stored; the profile screen lets the user store, change or remove it). THE choice and the exact number the user saw SHALL be recorded with that user's approval (`share_contact`, `shared_phone` on `trade_approvals`) and cannot be changed after the approval; later profile edits do not alter it. A re-prepared trade needs fresh consent. THE API default for an omitted `share_contact` is 0. WHEN `share_contact` is 1, THE request SHALL carry `shown_phone_hash` (SHA-256 of the number displayed on the card); IF it differs from the hash of the user's current profile number, THEN THE SYSTEM SHALL reject with `CONTACT_CHANGED`, store nothing, and return the current number for re-display, so stale consent never shares a different number.
- R-TRD-11.3 WHEN a trade commits, THE receipt SHALL snapshot each party's phone number only if that party consented, and SHALL show it only to the other party. Each party decides independently; consent is not reciprocal. Where no number is shared, THE receipt SHALL say so.
- R-TRD-11.4 THE contact snapshot SHALL be immutable and visible only to the two parties. THE audit record SHALL state only that sharing occurred (never the number). THE number SHALL be excluded from logs, trace, model context, idempotency and pending-action result records, stored messages and speech caches, and receipt responses SHALL be per-viewer with `Cache-Control: no-store`. THE UI SHALL say that a number is shared as entered and not verified.
- R-TRD-11.5 Contact data SHALL be sent to a party's client only after commit, never while the trade is pending or after cancellation or expiry.

---

## 12. Security and responsible AI (R-SEC)

### R-SEC-01 — Prompt-injection resistance (P0)
- R-SEC-01.1 Authorization SHALL never depend on model output or prompt text; it SHALL be enforced by the `Validator` and service layer.
- R-SEC-01.2 User-typed or provider-supplied free text (display names, handles, variety, notes, market names, transcripts of other users) SHALL NOT enter the model context (R-AGT-03.3). Control and bidirectional characters SHALL be stripped at write time.
- R-SEC-01.3 A test corpus of injection strings stored in listing notes, variety, display names and market fields SHALL NOT cause any unauthorized tool call or approval, and an automated test SHALL assert that the rendered prompt bytes contain none of those strings.
- R-SEC-01.4 Approval cards and receipts SHALL show the counterparty's handle together with the display name.

### R-SEC-02 — SQL and input safety (P0)
- R-SEC-02.1 ALL SQL SHALL use bound parameters; string-built SQL SHALL fail a static check run by `make check` (no hosted CI is required).
- R-SEC-02.2 EVERY request body SHALL be validated by Pydantic with size limits.

### R-SEC-03 — Abuse limits (P0)
- R-SEC-03.1 THE SYSTEM SHALL rate-limit login (per handle and IP, R-AUTH-02.3), registration (per IP), voice upload (30/min per user) and agent turns (20/min per user).
- R-SEC-03.2 FOR visitors (market GET requests included) THE SYSTEM SHALL limit, per IP and per anonymous visitor cookie: voice uploads to 6 per minute and 60 per hour, agent turns to 6 per minute and 60 per hour, speech synthesis to 6 per minute, and audio duration to 15 seconds. Visitor market GET requests SHALL be limited to 30 per minute and 300 per hour per IP, and a global visitor budget SHALL keep total provider calls under 50 % of the provider quota (R-DATA-04.3). ASR and TTS SHALL each run one job at a time with a bounded queue (at most 4 waiting). Byte size (at most 400 KB for visitors) and declared duration SHALL be checked before decoding. THE limiter store SHALL be size-bounded (LRU). `X-Forwarded-For` SHALL be trusted only from addresses in `TRUSTED_PROXIES` (default none); behind Docker Desktop NAT all local clients may share one address, so every limit is a configuration value that tests and demos can raise. Exceeding a limit returns HTTP 429 with a localized "please wait" message. The numbers are initial targets to be tuned after measurement.

### R-SEC-04 — Secrets and logs (P0)
- R-SEC-04.1 Optional keys (`DATA_GOV_IN_API_KEY`, `GEMINI_API_KEY`) SHALL be read from environment only and SHALL NOT appear in logs, responses or the repository.
- R-SEC-04.2 Logs SHALL NOT contain passwords, session tokens, audio, or full transcripts at INFO level.

### R-SEC-05 — Audit (P0)
- R-SEC-05.1 `audit_log` SHALL be append-only, enforced by database triggers that reject `UPDATE` and `DELETE`, and SHALL be written in the same transaction as the audited change.

### R-SEC-06 — Optional cloud inference (P2)
- R-SEC-06.1 WHERE `GEMINI_API_KEY` is set, THE SYSTEM SHALL still default to local inference and SHALL use cloud inference only after the user turns on a per-session switch that discloses what leaves the device (transcript text, tool schemas, compact state; never audio, passwords or other users' data).

### R-SEC-07 — Network exposure (P0)
- R-SEC-07.1 THE `llm` container SHALL NOT publish a host port and SHALL be reachable only on the compose network.

### R-SEC-08 — Honest voice statements (P0)
- R-SEC-08.1 THE documentation and UI SHALL NOT claim voice is biometric identity verification.

### R-SEC-09 — Dependencies and licences (P0)
- R-SEC-09.1 THE project SHALL be licensed under Apache License 2.0 (`LICENSE` at the repository root, `NOTICE` per Apache-2.0 §4). THE repository SHALL pin Python (lockfile), Node (lockfile), base images (full digest), model revisions (full SHA) and SHALL include `THIRD_PARTY_NOTICES.md` preserving third-party obligations: CC-BY-4.0 attribution for Indic Tiny TTS and the AI4Bharat Rasa dataset; Apache-2.0 for Qwen3; MIT for faster-whisper, Whisper weights conversion, Vocos, Matcha-TTS and llama.cpp; GPL-3.0 for eSpeak NG if used (P2, invoked as a separate process, source offered per its licence); Government Open Data License - India for Agmarknet data. Model weights and datasets are **not** relicensed by the project licence.

---

## 13. User interface (R-UI)

### R-UI-01 — Layout and touch (P0)
- R-UI-01.1 THE UI SHALL be mobile-first in layout (360 px minimum width) with interactive targets at least 48×48 CSS px and 8 px spacing.
- R-UI-01.2 THE base text size SHALL be at least 18 px; body text contrast at least 4.5:1 and non-text UI contrast at least 3:1 (WCAG 2.2 AA); keyboard focus SHALL be visibly indicated.
- R-UI-01.3 THE UI SHALL bundle web fonts that cover English, Devanagari and Telugu (Noto family) so that glyphs render without system fonts.

### R-UI-02 — Voice-native controls (P0)
- R-UI-02.1 THE UI SHALL provide a prominent microphone control with distinct `idle`, `listening`, `processing`, `speaking` and `awaiting approval` states communicated by text, icon and color, not color alone, and a "still working" cue after 5 seconds of processing.
- R-UI-02.2 THE UI SHALL provide a language selector showing each language's status (R-LANG-01.4) in the user's language where a catalog exists.

### R-UI-03 — Conversation and cards (P0)
- R-UI-03.1 THE UI SHALL show a conversational transcript with inline cards for: market intelligence, listing, requirement, match, offer, approval, receipt.
- R-UI-03.2 THE market card SHALL show min/median/max (or the single-price statement of R-DATA-07.4), number of distinct markets, observation date, freshness label, provider and attribution, and prices per kg and per quintal.
- R-UI-03.3 THE approval card SHALL show exact terms, the unit and total in words and digits, the counterparty's handle and display name, the warning of R-MKT-01.4 when it applies, a read-aloud control (browser or neural voice), and large Approve and Reject controls.

### R-UI-04 — Negotiation, inbox, history (P0)
- R-UI-04.1 THE UI SHALL provide a negotiation workspace (a timeline with counter, accept, decline and withdraw), an inbox of items awaiting the user, and a history list with receipts.

### R-UI-05 — Transparency (P0)
- R-UI-05.1 THE UI SHALL show model readiness and data freshness indicators and the expandable execution trace of R-AGT-10, placed in a status area reachable from every screen.

### R-UI-06 — Accessibility (P0/P1)
- R-UI-06.1 EVERY control SHALL have an accessible name, visible focus, and keyboard operability; `prefers-reduced-motion` SHALL be honored.
- R-UI-06.2 THE UI SHALL avoid free-form entry except registration and the text box; numeric corrections SHALL be possible with steppers or large number buttons.
- R-UI-06.3 THE automated accessibility check SHALL report zero serious or critical violations on the approval card (P0) and on each screen (P1).

### R-UI-07 — No dead controls (P0)
- R-UI-07.1 EVERY visible control SHALL perform a real function or SHALL be absent. A Playwright test SHALL click every control on each screen without error.

### R-UI-08 — Solo evaluation path (P0)
- R-UI-08.1 THE README SHALL contain a 3-minute "evaluate alone" script: a normal window for user A, a private window for user B, `http://localhost:<port>`, and the exact steps of the acceptance scenario.
- R-UI-08.2 THE UI SHALL show a dismissible help card on the Deals screen with the same instructions as plain text (no data).

---

## 14. Non-functional targets (R-NFR) — targets only, to be measured

- R-NFR-01 (P0) Market lookup answered from cache in ≤ 500 ms server time at p95 on the reference machine.
- R-NFR-02 (P0) Approval and commit API calls complete in ≤ 300 ms at p95 with no model load.
- R-NFR-03 (P1) A voice turn of ≤ 10 s speech with one read tool returns a transcript, reply text and card in ≤ 15 s at p50 on a 4-core CPU. If missed, the spike report SHALL record the measured value and the fallback chosen.
- R-NFR-04 (P0) Peak memory of both containers with LLM and ASR (and TTS if built) loaded SHALL be measured and documented, including the Docker Desktop WSL2 memory cap on Windows; working assumption: 8 GB host RAM.
- R-NFR-05 (P1) Branch coverage of `domain/`, `tools/` and the validator ≥ 90 %.
- R-NFR-06 (P0) Code SHALL pass `ruff`, `mypy --strict` on `domain/` and `tools/`, and `tsc --noEmit`, run by `make check`.
- R-NFR-07 (P0) Logs SHALL be structured JSON with request id, and SHALL contain no PII beyond the user id.

---

## 15. Hackathon compliance (R-HACK)

- R-HACK-01 (P0) THE public GitHub repository `https://github.com/mahesh-mettireddy/mandivoice` (already created, public, empty on 2026-11-29) SHALL contain ≥ 300 lines of original application code written during the hackathon, measured by `scripts/loc_count.py`, with commit history inside the hackathon window, and an Apache-2.0 `LICENSE` at the root.
- R-HACK-02 (P0) The submission SHALL include a YouTube video (public or unlisted) of at most 3 minutes showing real, unscripted application behavior.
- R-HACK-03 (P0) The submission SHALL include a text-readable PDF deck covering problem, solution, market, dependencies and go-to-market.
- R-HACK-04 (P0) The submission SHALL show evidence that Wispr Flow was used for voice-driven development (dated screenshots or history exports collected during the build), without claiming Wispr API integration.
- R-HACK-05 (P0) Every claim in README, deck and video SHALL appear in `docs/HACKATHON_COMPLIANCE.md` §3 with its evidence.
- R-HACK-06 (P0) Submission SHALL be complete before the official cutoff, **2026-11-30 23:59 IST (confirmed by organizer emails per the project owner)**, with at least one hour spare.

---

## 16. Acceptance scenario (normative)

Starting from empty databases, the following SHALL work end to end with different commodities, quantities, users, locations and phrasings, and SHALL NOT be hard-coded (R-ZMD-03.2). Languages used are the evaluation targets; each language's status governs what the demo may claim, and at least one language SHALL pass the whole scenario by voice with spoken replies (R-LANG-04).

0. A visitor (not registered) speaks a price question ("what is the tomato price in Hyderabad?"). The agent runs in visitor mode, calls `get_market_prices`, shows the market card with provenance and speaks the answer in the same language.
1. User A registers and says in Telugu that they have 500 kg of tomatoes near Hyderabad and asks for the market price and help to sell. The agent calls `get_market_prices`, asks for any missing slot (for example the asking price and its unit), recommends a price from R-DATA-07, creates a draft listing, and presents an approval card. A taps Approve and the listing is published.
2. User B registers independently and says in Hindi that they need 500 kg of tomatoes near Hyderabad and want a seller. The agent calls `search_sellers` and `rank_matches` and finds A's listing from stored records.
3. B and A negotiate with offers and counteroffers by voice. Each submission is approved by the submitting user's tap.
4. Terms are agreed. The recipient of the final offer triggers `prepare_trade` and approves; the other party approves the identical `terms_hash`.
5. The backend commits once, reduces inventory, creates the receipt, and each user sees and hears a confirmation in their own language, rendered from the stored record. Each party's phone number appears on the receipt of the other party only if that party consented on the approval card (R-TRD-11).
6. Both users retrieve the trade through history, by voice and in the UI.
7. If the recipient submits a counteroffer after `prepare_trade`, the pending trade is cancelled with `TERMS_CHANGED` and earlier approvals cannot commit anything (R-TRD-03.1).
8. If no seller had existed in step 2, B hears that none exist yet and is offered a purchase requirement (R-ZMD-02).

---

## 17. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 2026-11-29 | Initial draft |
| 1.3 | 2026-11-29 | Final-review fixes: visitor limits widened (market GET, global budget, ASR/TTS queues, caps before decode, trusted proxies, purge), contact number snapshotted at approval with leak-path coverage, independence defined for validation (R-LANG-04.5/.6), deterministic fallback when LLM not ready, eSpeak licence noted. |
| 1.2 | 2026-11-29 | Approval corrections: voice-first never traded away (R-LANG-04 release gate); real ASR + dynamic tool execution + spoken output mandatory for one validated language (neural TTS now P0 for it); visitor voice market discovery with rate limits (R-AUTH-03, R-AGT-01.3, R-SEC-03.2); consent-based contact sharing P0 (R-TRD-11); deadline confirmed 2026-11-30 23:59 IST; repository exists; Apache-2.0 licence; vertical-slice task order. |
| 1.1 | 2026-11-29 | Applied Goldfish findings: immutable trade terms (no `terms_version`); draft content hash and atomic pending-action decision; ModelView allowlist and no free text in model context; visitor agent removed; requirement-side offers deferred; provider chain simplified; geography and place resolution added; price-unit and role grounding; login/Origin/Host/session rotation; throttling by (handle, IP); audit in-transaction and `synchronous=FULL`; evaluation thresholds made count-based; neural TTS moved to P1; solo-evaluation path; accessibility and font additions; terminology defined. |
