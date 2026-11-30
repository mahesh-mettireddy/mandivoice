# MandiVoice

A voice-first commerce agent for Indian farmers, traders and small businesses. You speak a goal. The agent finds real wholesale prices, drafts a listing or a buying need, finds a counterparty, helps you negotiate, and records a trade only after **both people tap to approve identical terms**.

Built for the Scaler × Wispr Flow hackathon, theme "Livelihoods and Small Business". Licence: Apache-2.0.

## Run it

```
docker compose up
```

Open http://localhost:8000. No API key, no `.env` and no manual model install are needed.

The first start downloads about 3.6 GB of pinned models (Qwen3-1.7B, Whisper small, Whisper large-v3-turbo for Hindi and Telugu, three Indic voices) from Hugging Face into a Docker volume. Every file is checked against a SHA-256 or git object hash in `models.lock.json`. A progress bar shows in the app. Price questions work as soon as the language model is ready.

Needs: Docker with at least 4 GB of memory for its VM, about 8 GB disk, a CPU (no GPU). With less than about 6 GB, the larger Hindi and Telugu speech model is loaded for each recording and released afterwards, so those recordings take about a minute instead of about 20 s. Set `ASR_ROUTES=` (empty) in `.env` to turn the larger model off. A browser microphone needs `localhost` or HTTPS.

Optional settings are listed in `.env.example`.

## What works (and how we know)

Everything below was run on a dev machine (Windows, i5-8250U, 4 cores, 8 GB RAM). Evidence and dates are in `docs/HACKATHON_COMPLIANCE.md`, `docs/MODEL_EVALUATION.md` and `docs/TEST_PLAN.md`.

| Capability | State |
|---|---|
| Market prices from Agmarknet (via a public mirror), with source, date and freshness | Works. Falls back to a stored observation cache, then a dated snapshot, then says "unavailable". |
| Speak or type a goal; the model chooses the next tool, code builds the arguments and checks them | Works (planner on 35 held-out phrases: 29 to 30 right actions, 32 to 33 right goals, native and Docker runs). |
| Two-user flow: price → draft listing → publish → search → offer → counter → accept → both approve → receipt → history | Ran end to end with the real model, in Telugu and Hindi, text input. |
| Contact sharing after a trade, bound to the exact number shown | Works, covered by tests. |
| Visitors can ask prices by voice, rate-limited | Works. |
| Spoken replies in English, Hindi, Telugu | Works with synthetic round trips. |
| Docker Compose from a fresh clone | Ran on the dev machine: built, downloaded and checked models, two-user trade committed. |
| Tests recorded on 2026-11-30 | 112 backend tests and 13 single-worker browser tests (Playwright in Chrome, synthetic English microphone). Details and conditions: `docs/TEST_PLAN.md`. |

## Languages (honest status)

Twelve languages are targeted. **None is marked `verified`**, because verification needs recordings from independent speakers and a fluent reviewer (`docs/MODEL_EVALUATION.md`).

| Language | Status | Notes |
|---|---|---|
| English | experimental | Speech recognition good on synthetic audio. First candidate for verification. |
| Hindi | experimental | Uses the larger Whisper model. On synthetic audio it heard 4 of 4 phrases correctly (small got the city and number wrong). No human speaker tested. About 20 s per recording with 6 GB or more for Docker, about a minute with 4 GB. |
| Telugu | experimental | Uses the larger Whisper model. On synthetic audio 4 of 4 phrases were usable, with some wrong words (small returned looping garbage). No human speaker tested. About 20 s per recording with 6 GB or more for Docker, about a minute with 4 GB. |
| Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Assamese, Urdu | unavailable | Targeted only. |

The app shows each language's status next to its name.

## Known limits (2026-11-30)

- **First start:** after the models download, the language model needs about two minutes to read its prompt. The status line says "preparing" until then. Price questions still work through simple rules.
- **Memory:** Docker Desktop gives its VM half of the machine's RAM by default (3.8 GB on the 8 GB dev machine). On a VM under 6 GB the app runs the large Hindi and Telugu recognizer in a short-lived process so the language model keeps its memory, loads only the English voice at start, and refuses to start the large model if it would not fit.
- **Speed on a CPU laptop:** with the model warm, one planning step took roughly 4 to 15 s inside Docker on the dev machine. If the model takes more than 25 s the app falls back to rules and says so.
- **Hindi and Telugu speech:** an independent tester got repeated or cut-off text from the microphone in both, using the small model. Those two languages now use the larger model, which did better on synthetic audio but has not been tested with human speakers. Text that still looks like a loop is rejected and the words go to the edit box. Typing always works.
- **Independent audit:** an outside tester scored the earlier build 65/100. Findings and fixes: `docs/reviews/ACCEPTANCE_AUDIT.md`.

## Safety design

- The model only returns `{goal, action}` from a list that code has already narrowed. It never sees user ids, secrets, other users' data or other users' free text, and it never executes anything.
- Publishing, offers, counteroffers, trade preparation and cancellation each create an approval card. Nothing happens until the signed-in user taps.
- A trade commits only when both parties approve the same terms hash, in one database transaction that also updates stock and writes the receipt. Trade terms never change after creation.
- Money is integer paise per kg and quantity is integer grams. No floating point.
- Every spoken or written confirmation of a price, quantity, total or party is filled from a template using stored values, not generated by the model.
- Market data, listing notes and display names are treated as untrusted input.
- No audio is stored. No payment, logistics or legal contract is handled. A trade is a recorded agreement, not a contract.

## No mock data

The running app has no fabricated prices, users, offers or replies. Test fixtures live only in `backend/tests/`. An empty marketplace is a normal state, and the app says so.

## Develop

```
cd backend && uv sync && uv run pytest -q
uv run ruff check . && uv run mypy app/domain app/tools --strict
cd ../frontend && npm ci && npm run build && npx tsc --noEmit
```

Run the app without Docker: start a llama.cpp server on port 8080 with `Qwen3-1.7B-Q4_K_M.gguf`, then run `uvicorn app.api.app:app` from `backend/` with `MODELS_DIR` pointing at your models folder.

Browser tests (app running): `cd frontend; python ../scripts/make_fake_mic.py tests/e2e/tomato_price_en.wav; FAKE_MIC_WAV=$PWD/tests/e2e/tomato_price_en.wav npm run e2e`

Scripts: `scripts/build_snapshot.py` (dated Agmarknet snapshot), `scripts/build_lock.py` (model lock file), `scripts/eval_planner.py` (planner evaluation).

## Try it alone

Open the app in a normal window as the seller and in a private window as the buyer, both at the same address. Register two users and follow the deal flow.

## Demo and deck

- Pitch deck (PDF, selectable text): `docs/deck/MandiVoice_pitch_deck.pdf`
- Demo video script: `docs/DEMO_SCRIPT.md`

## Specs and docs

- Requirements, design, tasks: `.kiro/specs/voice-to-deal/`
- Product, architecture, test plan, decisions: `docs/`

## Credits and data

Prices: Agmarknet, Government of India, under the Government Open Data License - India, through the public mirror `api.dharun.dev`. Models, voices and libraries and their licences are listed in `THIRD_PARTY_NOTICES.md`.
