<h1 align="center">MandiVoice</h1>

<p align="center"><b>Ask the mandi. In your language.</b><br>
A voice-first market assistant for Indian farmers, traders and small businesses.</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence: Apache-2.0" src="https://img.shields.io/badge/licence-Apache--2.0-1E7A4C"></a>
  <img alt="Runs with docker compose up" src="https://img.shields.io/badge/run-docker%20compose%20up-2E4A7D">
  <img alt="No API key, no GPU" src="https://img.shields.io/badge/no%20API%20key-no%20GPU-F2A900">
  <img alt="Languages: English, Hindi, Telugu (experimental)" src="https://img.shields.io/badge/voice-en%20%7C%20hi%20%7C%20te%20(experimental)-D2432A">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#what-was-run-and-how-we-know">What was run</a> ·
  <a href="#languages-honest-status">Languages</a> ·
  <a href="#safety-design">Safety</a> ·
  <a href="docs/deck/MandiVoice_pitch_deck.pdf">Pitch deck (PDF)</a>
</p>

<p align="center"><img src="docs/img/home.png" alt="MandiVoice home screen: voice orb, example questions and what runs when you speak" width="860"></p>

You speak or type a goal in English, Hindi or Telugu. MandiVoice looks up reported wholesale prices from Indian *mandis* (regulated agricultural markets), drafts a listing or a buying need, finds another registered user to trade with, and helps you negotiate. It records a trade only after **both people tap to approve identical terms**.

| | |
|---|---|
| **Problem** | Small growers usually learn prices from the buyer. The official price data (Agmarknet, Government of India) is published on websites built for reading and typing. |
| **Goal** | Answer a price question by voice in the user's language, show where the number comes from, and let two people agree a trade without anything being committed for them. |
| **Runs on** | One `docker compose up`: the app plus a local Qwen3-1.7B model on the CPU. No API key, no GPU, no cloud AI. |
| **Not included** | Payments, transport, legal contracts, identity checks (KYC) and notifications. A trade here is a recorded agreement between two users. |

### At a glance

- **Voice in, voice out.** Whisper hears you, and Indic text-to-speech answers in English, Hindi or Telugu.
- **Honest prices.** Each price card shows the reported Agmarknet price per kg, the range across markets, the report date, freshness and the source. They are never shown as buyer offers.
- **The model suggests, code checks.** The model picks one allowed step. Code fills in every number and validates it.
- **Two-key deals.** Every write step is an approval card. A trade is recorded only when both people approve the same hashed terms.
- **Zero mock data.** An empty marketplace is a normal state.

## Quick start

```
docker compose up
```

1. Open http://localhost:8000. No API key, no `.env` file and no manual model install are needed.
2. **Wait for Ready.** The status line next to the microphone button reads "Ready · Tap and speak" once everything has loaded.
   - On the first start the app downloads about 3.6 GB of pinned models from Hugging Face into a Docker volume, with a progress bar.
   - After the download, loading takes about 5 minutes on a 4-core laptop. Later starts skip the download.
   - Every model file is checked against a SHA-256 or git object hash in [`models.lock.json`](models.lock.json).
3. Try it. Tap the microphone and say "What is the tomato price in Hyderabad", or tap one of the example buttons.

**Needs:**
- Docker and a CPU (no GPU).
- At least 8 GB of free disk. This is an estimate: the images plus 3.6 GB of models.
- **6 GB of memory or more for Docker** (Docker Desktop → Settings → Resources → Memory). Docker Desktop's default is half the machine's RAM, so an 8 GB laptop gets about 4 GB. The app still runs with 4 GB, but Hindi and Telugu recordings then take about a minute each.
- A browser microphone needs `localhost` or HTTPS.

**Settings:**
- Optional settings are in [`.env.example`](.env.example).
- `APP_PORT` sets a port other than 8000.
- `PUBLIC_BASE_URL` is needed if you serve the app under a host name other than localhost or a private IP address. Other host names are refused.

**Reset the marketplace:** run `docker compose down`, then `docker volume rm <folder-name>_mandi-data`. The models volume is kept, so nothing is downloaded again.

### Getting the best speed on your machine

The fast setup is the default, so you don't need to change anything:
- The planner asks the model for a two-word answer, not JSON.
- Clear price questions skip the model.
- The model's prompt cache is warmed at start.

Threads follow the CPUs Docker gives the containers:
- **Language model:** half of the CPUs write the answer and all of them read the prompt.
- **Speech recognition:** half of the CPUs.

The model server prints what it chose at start, for example `llama-server: 8 CPUs seen, 4 threads, 8 batch threads`.

What helps most, in order:
1. **Memory for Docker: 6 GB or more.** This keeps the language model and the larger Hindi and Telugu speech model in memory together. Outside Docker, with memory to spare, Hindi and Telugu recordings took 21 to 29 s each. A Docker VM with 6 GB has not been measured; it should avoid the one-minute times seen at 3.8 GB and the model reload from disk after a recording.
2. **More CPUs for Docker** (Docker Desktop → Settings → Resources → CPUs). More cores read the prompt faster. Threads adapt to the new count on the next start.
3. **Wait for Ready after a restart.** Reaching Ready includes about 70 s of prompt warm-up on a 4-core laptop (measured on a temporary server). Asking before Ready waits for that warm-up.

To override the automatic choice, set `LLM_THREADS`, `LLM_BATCH_THREADS` or `ASR_CPU_THREADS` in a `.env` file next to `docker-compose.yml`. The keys are listed in [`.env.example`](.env.example).

All timings in this README come from one 4-core laptop with a 3.8 GB Docker VM, which is a small setup. Other machines have not been measured. The automatic thread choice was checked on that machine only, where it picks the same 4 and 8 threads that were measured.

Models are not stored in git. They total about 3.6 GB, which is over GitHub's file limit, and the project rules keep model files out of the repository. On first start the app downloads the exact pinned revisions listed in [`models.lock.json`](models.lock.json) and checks each file's hash, so every machine runs the same models.

## How it works

```
 Browser (React SPA)  ──HTTP──►  app container (FastAPI, port 8000)                    llm container (not published)
   microphone, cards,            ├─ speech in:  faster-whisper small (English)         llama.cpp server
   approval taps                 │              large-v3-turbo (Hindi, Telugu)         Qwen3-1.7B Q4_K_M
                                 ├─ agent loop: StateGuard → planner ─────────────────►  returns 'goal action'
                                 │              → validator → tool → template reply
                                 ├─ tools:      prices, listings, offers, trades (approval-gated)
                                 ├─ data:       SQLite (WAL), audit log, receipts
                                 ├─ prices:     Agmarknet via api.dharun.dev → cache → dated snapshot
                                 └─ speech out: Indic Tiny TTS (ONNX) in en / hi / te
```

The agent handles each turn in four steps:

1. **StateGuard** works out which actions this user may take now. For example, a visitor may only look up prices, and "publish" is offered only when a draft exists.
2. **The agent loop** handles a clear, standalone price question with a known crop directly: code calls the read-only price tool, and "Show steps" labels this `direct`. Every other turn goes to the language model. The model answers with two words, a goal and one action from the allowed list. A grammar limits it to exactly those words.
3. **Code builds the arguments.** Crop, quantity, price and place come from the user's own words and from the database. The validator checks them, and an explicit-intent check refuses any write step the current words do not ask for.
4. **Write steps** (publish, offer, counteroffer, accept, cancel) create an approval card. Nothing is written until the signed-in user taps Approve.

While a turn runs, Talk shows the agent's steps live (heard, understood, checked, ran, answered), then keeps the first planning step and the first tool under each answer with their timings. A step that needs your approval shows "Waiting for your tap" until you tap. Progress events carry no prompts or arguments.

**Stack:** React 19, TypeScript 5, Vite 8 and Tailwind 4 for the frontend. Python 3.11, FastAPI and Pydantic v2 for the backend, with SQLite. Speech uses faster-whisper 1.2 (CTranslate2) and ONNX Runtime. The language model runs on llama.cpp server `v1.1.0`, pinned by image digest, using Qwen3-1.7B. Exact versions are in `backend/uv.lock` and `frontend/package-lock.json`. Specs: `.kiro/specs/voice-to-deal/`.

## What was run (and how we know)

Everything below ran on one dev machine: Windows 11, i5-8250U, 4 cores, 8 GB RAM, Docker Desktop with a 3.8 GB VM. All runs were on 2026-11-30. Commands and results are in [`docs/TEST_PLAN.md`](docs/TEST_PLAN.md). Model, speech and timing numbers are in [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md).

**Synthetic audio** below means speech produced by the app's own text-to-speech voices. It is fed to the recognizer, or played into Chrome as a fake microphone. It is cleaner than a real person speaking.

**No language has been validated with human speakers on the current build.** An independent tester used a real microphone on an earlier build. English passed, and Hindi and Telugu failed ([`docs/FINAL_QA_AUDIT.md`](docs/FINAL_QA_AUDIT.md)). Those two languages have changed since then and have been retested with synthetic audio only.

| What | Result |
|---|---|
| Price lookup from Agmarknet (through the public mirror `api.dharun.dev`), with source, report date and freshness | Works. If the mirror fails, the app uses its local cache, then a bundled dated snapshot, and then says "unavailable". |
| Direct price path (clear price question, model skipped) | Typed through the API on the rebuilt Docker stack: 0.84 to 1.72 s (median 0.93 s, three questions). The same kind of question through the model before this change: median 7.5 s. |
| Model step latency | Per planner call, median 9.43 s before and **5.10 s after** the compact answer format and `-tb 8` (four phrases, warm cache, on a temporary server with `-c 8192 -np 2`). Typed turns that use the model took 4.2 to 7.0 s afterwards. Details: `docs/MODEL_EVALUATION.md` section 8. |
| Planning by the language model (all other turns) | 35 test phrases in English, Hindi and Telugu that were not in the model's examples. With the current answer format in Docker: 31 picked the right step and 31 the right goal (earlier runs: 29 to 30 steps, 32 to 33 goals). A wrong choice cannot write anything by itself: write steps need the user's words to ask for them, and then a tap. |
| Two-user deal: price, draft listing, publish, search, offer, counteroffer, accept, both approve, receipt, history | Ran end to end with the real model in Docker, Telugu seller and Hindi buyer, **typed**. Stock went down and both users could open the receipt. |
| English microphone price question in Chrome | Passed with synthetic audio. The heard text was exact, the price lookup ran, and the card showed price per kg, place, report date and source. |
| Contact sharing after a trade, tied to the exact phone number shown | Covered by backend tests. |
| Visitors (not signed in) can ask prices, rate-limited | Covered by backend tests. |
| Spoken replies in English, Hindi and Telugu | Audio is produced. Nobody has listened to check pronunciation. |
| `docker compose up` from a fresh clone | Done on the dev machine only: a fresh clone, then rebuilt at each commit up to `6b93d2b`. Models downloaded and checked, two-user trade committed. Not tried on a second machine. The stack was rebuilt again with the direct price path, live progress and the faster planner, and checked with typed turns and the planner test phrases. |
| Automated tests | 126 backend tests pass (`pytest`), and ruff and strict mypy pass on `app/domain` and `app/tools`. Browser tests use Playwright in Chrome with one worker. The 4-test demo rehearsal passed 4 of 4 in two runs on build `c9dfd88`. A later pass ran 15 targeted layout, language and cancellation cases, and all 15 passed. On the redesigned UI (commit `e1838c6`), 14 of 14 browser tests passed: 10 layout checks and the 4-test demo rehearsal (`docs/TEST_PLAN.md`, last row). In full runs the older voice test can hit the visitor rate limit or time out while the model is busy. It passes when run alone. |

## Languages (honest status)

Twelve languages are targeted. **None is `verified`.** Verified would need recordings from independent speakers and a fluent reviewer.

- `experimental` means the language works in the app but has not been checked by people.
- `unavailable` means the language is listed but not supported. You can still select it, but speech goes to an untested recognizer and replies come back in English.

| Language | Status | Notes |
|---|---|---|
| English | experimental | Whisper small. Synthetic audio: 3 of 3 test phrases near-exact. |
| Hindi | experimental | Whisper large-v3-turbo. Synthetic audio only: 4 of 4 phrases heard correctly. The small model got the city and a number wrong. About 20 to 30 s per recording outside Docker with enough memory, and about a minute in a 4 GB Docker VM. |
| Telugu | experimental | Whisper large-v3-turbo. Synthetic audio only: 4 of 4 phrases usable, with some wrong words. The small model returned looping text. Timing is the same as Hindi. |
| Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Assamese, Urdu | unavailable | Listed, not supported. |

The app shows each language's status next to its name.

## Known limits (2026-11-30)

- **Speed:**
  - Clear price questions skip the language model.
  - Every other turn waits for the model on the CPU, which answers one request at a time. One planning step now usually takes 4 to 7 s with the model warm, up to about 12 s (median 5.1 s per call), and up to about 70 s right after a restart, before the prompt cache is warm.
  - The app waits up to 90 s for a model step. Only if the model is not ready or fails does it use simple keyword rules, and it says so.
  - A **Cancel** button appears while you wait.
- **Memory:** with less than about 6 GB, the app saves memory in three ways:
  - It runs the large Hindi and Telugu recognizer in a short-lived separate process, so the language model keeps its memory.
  - It loads only the English voice at start. The Hindi and Telugu voice files are downloaded but loaded on first use.
  - It does not start the large recognizer if it would not fit, and uses the small one instead.
- **Hindi and Telugu speech:** an independent tester got repeated or cut-off text from the microphone with the small model. These two languages now use the larger model, which did better on synthetic audio only. Text that looks like a loop is rejected. Unsure results are shown for you to check before anything is sent. Typing always works.
- **English-only labels:** some approval-card warnings, for example a price far from the market, are shown in English in every language.
- **One unexplained failure:** in one rehearsal, right after the app container was recreated, the first request showed "No connection to the server". The next runs passed. Wait for Ready before use.
- **Independent audit:** an outside tester scored an earlier build 65/100 (no-go). The low score came mostly from Hindi and Telugu speech, wrong write steps and layout. After the fixes, their follow-up on the rebuilt version was a conditional go for an English-voice demo with typed Hindi and Telugu. Details: [`docs/reviews/ACCEPTANCE_AUDIT.md`](docs/reviews/ACCEPTANCE_AUDIT.md) and [`docs/FINAL_QA_AUDIT.md`](docs/FINAL_QA_AUDIT.md).

## Safety design

- **The model only picks a step.** It returns a goal (price, sell, buy, negotiate, history, other) and one action from a list that code builds for the current user and state. It never writes amounts, prices or names; code takes those from the user's own words and from the database. The model never sees user ids, phone numbers, secrets or other users' text, and it never runs anything.
- **Every commitment is a tap.** Publishing, offers, counteroffers, accepting an offer and cancelling a trade each show an **approval card** with the exact stored terms. Nothing happens until the signed-in user taps Approve.
- **Both people approve the same terms.** A trade's terms are fixed when it is created: crop, quantity, price, total and the two parties. A fingerprint of them, the "terms hash", is stored. The trade commits only when both parties approve that same fingerprint. Commit, stock update and receipt happen in one database transaction. If the terms changed, the approval is refused.
- Money is stored as whole paise per kg (1 rupee = 100 paise), and quantity as whole grams. No floating point is used for money or quantities.
- Every spoken or written confirmation of a price, quantity, total or party is filled from a template with stored values. None is generated by the model.
- Market data, listing notes and display names are treated as untrusted input.
- **Phone numbers:** a number is shared only if a person ticks the box on their own trade approval. Only the number shown to them at that moment is shared, and only with the other party after both approve.
- **Data kept:** no audio is ever stored. The text of your requests is saved with your account. Visitor conversations are deleted after 24 hours.

## No mock data

The running app has no fabricated prices, users, offers or replies. Test fixtures live only in `backend/tests/` and `frontend/tests/`. An empty marketplace is a normal state, and the app says so.

## Try it alone

1. Open the app in a normal window (seller) and a private window (buyer), both at http://localhost:8000.
2. In each window, open the Account tab and register. You need a handle, name, password, language, state and district.
3. As the seller, in Talk, say or type "I want to sell 500 kg of tomatoes at 22 rupees per kg". Tap Approve on the card.
4. As the buyer, say or type "I need 300 kg of tomatoes, find a seller", or use Deals → Find sellers. Tap New offer, set a price and tap Approve.
5. As the seller, go to Deals → Accept → Approve. Then, as the buyer, go to Deals → Approve. Both can open the receipt.

## Develop

The backend needs Python 3.11 and [uv](https://docs.astral.sh/uv/). The frontend needs Node 22.

```
cd backend
uv sync
uv run pytest -q
uv run ruff check .
uv run mypy app/domain app/tools --strict
cd ../frontend
npm ci
npm run build
```

**Run without Docker:**
1. Start `llama-server` from llama.cpp on port 8080 with the GGUF file. The flags used are in [`docker-compose.yml`](docker-compose.yml).
2. In `backend/`, run `uv run uvicorn app.api.app:app --port 8000`.
3. Set `MODELS_DIR` to a folder laid out like the Docker models volume (`llm/`, `asr/small/`, `asr/turbo/`, `tts/<language>/`). Set `LLM_BASE_URL` if the model server is not at `http://127.0.0.1:8080`.

The app downloads any missing models into `MODELS_DIR` on start. This non-Docker path is not part of the recorded runs.

**Browser tests** need the app running:
1. Make the synthetic microphone file: `python scripts/make_fake_mic.py frontend/tests/e2e/tomato_price_en.wav`.
2. Set the environment variable `FAKE_MIC_WAV` to its absolute path.
3. Run `npm run e2e` in `frontend/`.

**Scripts:**
- `scripts/build_snapshot.py` builds the dated Agmarknet snapshot.
- `scripts/build_lock.py` builds the model lock file.
- `scripts/eval_planner.py` runs the planner test phrases.
- `scripts/latency_probe.py` times typed turns.

## Project checklist

| Requirement | Where |
|---|---|
| Public repository and licence | This repository, [`LICENSE`](LICENSE) (Apache-2.0), [`NOTICE`](NOTICE) |
| Root `docker-compose.yml`; starts with `docker compose up` | [`docker-compose.yml`](docker-compose.yml): two services, `app` on port 8000 and `llm`, which is not published |
| No mandatory API key or `.env` | All settings have defaults. Optional ones are in [`.env.example`](.env.example) |
| Pitch deck (PDF with selectable text) | [`docs/deck/MandiVoice_pitch_deck.pdf`](docs/deck/MandiVoice_pitch_deck.pdf) |
| Demo video script | [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) |
| Claims register and evidence | [`docs/COMPLIANCE.md`](docs/COMPLIANCE.md), [`docs/TEST_PLAN.md`](docs/TEST_PLAN.md) |
| Reviews | [`docs/reviews/`](docs/reviews/): independent acceptance audits and an Elephant–Goldfish review of this README |

## Specs and docs

- `.kiro/specs/voice-to-deal/`: requirements, design and the task list.
- `docs/`: product, architecture, decisions, the test plan with run logs, model evaluation, compliance and reviews.

## Credits and data

- **Prices:** Agmarknet, Government of India, under the Government Open Data License – India, read through the public mirror `api.dharun.dev`.
- **Models, voices and libraries:** they and their licences are listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). They are Qwen3 (Apache-2.0), Whisper and faster-whisper (MIT), llama.cpp (MIT) and Indic Tiny TTS (CC-BY-4.0, attribution required).
