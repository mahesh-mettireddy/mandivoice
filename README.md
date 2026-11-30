# MandiVoice

A voice-first market assistant for Indian farmers, traders and small businesses. You speak or type a goal. It looks up reported wholesale prices from Indian *mandis* (regulated agricultural markets), drafts a listing or a buying need, finds another registered user to trade with, helps you negotiate, and records a trade only after **both people tap to approve identical terms**.

Built for the Scaler × Wispr Flow hackathon, theme "Livelihoods and Small Business". Licence: Apache-2.0.

**Problem:** small growers usually learn prices from the buyer, and the official price data (Agmarknet, Government of India) lives on websites built for reading and typing. **Goal:** answer a price question by voice in the user's language, show where the number comes from, and let two people agree a trade without anything being committed for them.

**Not included:** payments, transport, legal contracts, identity checks (KYC) and notifications. A trade here is a recorded agreement between two users.

## Run it (for judges)

```
docker compose up
```

1. Open http://localhost:8000. No API key, no `.env` file and no manual model install are needed.
2. **Wait for Ready.** The line above the microphone reads "Ready · Tap and speak" when everything is loaded. On the first start the app downloads about 3.6 GB of pinned models from Hugging Face (Qwen3-1.7B language model, Whisper small and Whisper large-v3-turbo speech recognition, and the English, Hindi and Telugu Indic Tiny TTS voices) into a Docker volume, with a progress bar. After the download, loading takes about 5 minutes on a 4-core laptop. Later starts skip the download. Every model file is checked against a SHA-256 or git object hash in `models.lock.json`.
3. Try: tap the microphone and say "What is the tomato price in Hyderabad", or tap one of the example buttons.

Before Ready, price questions are designed to still get an answer: the app uses simple keyword rules instead of the language model and says so. This rules path is covered by tests, but the start-up window itself was not timed in a recorded run.

**Needs:** Docker, a CPU (no GPU), at least 8 GB free disk (estimate: images plus 3.6 GB of models). Give Docker **6 GB of memory or more** (Docker Desktop → Settings → Resources → Memory). Docker Desktop's default is half the machine's RAM, so an 8 GB laptop gets about 4 GB. The app still runs with 4 GB, but Hindi and Telugu recordings then take about a minute each (see Known limits). A browser microphone needs `localhost` or HTTPS.

Optional settings are in `.env.example`, for example `APP_PORT` to use a port other than 8000, and `PUBLIC_BASE_URL` if you serve it under a host name other than localhost or a private IP address (other host names are refused). To start again with an empty marketplace, remove the data volume: `docker compose down`, then `docker volume rm <folder-name>_mandi-data`. The models volume is kept, so nothing is downloaded again.

## What was run (and how we know)

Everything below ran on one dev machine (Windows 11, i5-8250U, 4 cores, 8 GB RAM, Docker Desktop with a 3.8 GB VM) on 2026-11-30. Commands and results: `docs/TEST_PLAN.md`. Model and speech numbers: `docs/MODEL_EVALUATION.md`.

"Synthetic audio" below means speech produced by the app's own text-to-speech voices and fed to the recognizer, or played into Chrome as a fake microphone. It is cleaner than a real person speaking. **No language has been validated with human speakers on the current build.** An independent tester used a real microphone on an earlier build: English passed, Hindi and Telugu failed (`docs/FINAL_QA_AUDIT.md`). Those two languages have changed since and were retested with synthetic audio only.

| What | Result |
|---|---|
| Price lookup from Agmarknet (through the public mirror `api.dharun.dev`), with source, report date and freshness | Works. If the mirror fails, the app uses its local cache, then a bundled dated snapshot, then says "unavailable". |
| Planning: the language model picks the next step from a short list, code fills in the details | 35 test phrases in English, Hindi and Telugu that were not in the model's examples: 29 to 30 picked the right step and 32 to 33 the right goal (two runs, native and Docker). A wrong choice cannot write anything by itself: write steps need the user's words to ask for them, and then a tap. |
| Two-user deal: price, draft listing, publish, search, offer, counteroffer, accept, both approve, receipt, history | Ran end to end with the real model, Telugu seller and Hindi buyer, **typed**. Stock went down and both users could open the receipt. |
| English microphone price question in Chrome | Passed with synthetic audio: the heard text was exact, the model picked the price lookup, and the card showed price per kg, place, report date and source. |
| Contact sharing after a trade, tied to the exact phone number shown | Covered by backend tests. |
| Visitors (not signed in) can ask prices, rate-limited | Covered by backend tests. |
| Spoken replies in English, Hindi, Telugu | Audio is produced. Nobody has listened to check pronunciation. |
| `docker compose up` from a fresh clone | Done on the dev machine only (fresh clone, then rebuilt at each commit up to `6b93d2b`): models downloaded and checked, two-user trade committed. Not tried on a second machine. |
| Automated tests | 116 backend tests pass (`pytest`, build `6b93d2b`). Browser tests (Playwright, Chrome, one worker): the 4-test demo rehearsal passed 4 of 4 in two runs on build `c9dfd88`. In full 17-test runs the older voice test can time out: the model serves one request at a time and the tests before it queue requests. It passes when run alone. |

## Languages (honest status)

Twelve languages are targeted. **None is `verified`.** Verified would need recordings from independent speakers and a fluent reviewer. `experimental` means the language works in the app but has not been checked by people. `unavailable` means the language is listed but not supported: you can still select it, but speech goes to an untested recognizer and replies come back in English.

| Language | Status | Notes |
|---|---|---|
| English | experimental | Whisper small. Synthetic audio: 3 of 3 test phrases near-exact. |
| Hindi | experimental | Whisper large-v3-turbo. Synthetic audio only: 4 of 4 phrases heard correctly (the small model got the city and a number wrong). About 20 to 30 s per recording outside Docker with enough memory, about a minute in a 4 GB Docker VM. |
| Telugu | experimental | Whisper large-v3-turbo. Synthetic audio only: 4 of 4 phrases usable with some wrong words (the small model returned looping text). Same timing as Hindi. |
| Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Assamese, Urdu | unavailable | Listed, not supported. |

The app shows each language's status next to its name.

## Known limits (2026-11-30)

- **Speed:** the language model runs on the CPU and answers one request at a time. On the dev machine one planning step took 4 to 23 s with the model warm (six typed turns: median 7.5 s; an independent retest saw 23 s). With a cold cache it took 55 to 75 s. If a step takes more than 25 s the app uses simple rules instead and says so. A **Cancel** button appears while you wait.
- **Memory:** with less than about 6 GB, the app runs the large Hindi and Telugu recognizer in a short-lived separate process so the language model keeps its memory. It loads only the English voice at start (Hindi and Telugu voices load on first use). It does not start the large recognizer if it would not fit, and uses the small one instead.
- **Hindi and Telugu speech:** an independent tester got repeated or cut-off text from the microphone with the small model. These two languages now use the larger model, which did better on synthetic audio only. Text that looks like a loop is rejected, and unsure results are shown for you to check before anything is sent. Typing always works.
- **English-only labels:** some approval-card warnings (for example, the price far from the market) are shown in English in every language.
- **One unexplained failure:** in one rehearsal right after the app container was recreated, the first request showed "No connection to the server". The next runs passed. Wait for Ready before use.
- **Independent audit:** an outside tester scored an earlier build 65/100 (no-go), mostly for Hindi and Telugu speech, wrong write steps and layout. After the fixes, their follow-up on the rebuilt version was a conditional go for an English-voice demo with typed Hindi and Telugu. Details: `docs/reviews/ACCEPTANCE_AUDIT.md` and `docs/FINAL_QA_AUDIT.md`.

## Safety design

- **The model only picks a step.** It returns a goal (price, sell, buy, negotiate, history, other) and one action from a list that code builds for the current user and state. It never writes amounts, prices or names: code takes those from the user's own words and from the database. The model never sees user ids, phone numbers, secrets or other users' text, and it never runs anything.
- **Every commitment is a tap.** Publishing, offers, counteroffers, accepting an offer and cancelling a trade each show an **approval card** with the exact stored terms. Nothing happens until the signed-in user taps Approve.
- **Both people approve the same terms.** A trade's terms (crop, quantity, price, total, the two parties) are fixed when it is created, and a fingerprint of them (the "terms hash") is stored. The trade commits only when both parties approve that same fingerprint. Commit, stock update and receipt happen in one database transaction. If the terms changed, the approval is refused.
- Money is stored as whole paise (1 rupee = 100 paise) per kg and quantity as whole grams. No floating point is used for money or quantities.
- Every spoken or written confirmation of a price, quantity, total or party is filled from a template with stored values, never generated by the model.
- Market data, listing notes and display names are treated as untrusted input.
- **Phone numbers** are shared only if a person ticks the box on their own trade approval, only the number shown to them at that moment, and only to the other party after both approve.
- **Data kept:** no audio is ever stored. The text of your requests is saved with your account. Visitor conversations are deleted after 24 hours.

## No mock data

The running app has no fabricated prices, users, offers or replies. Test fixtures live only in `backend/tests/`. An empty marketplace is a normal state, and the app says so.

## Try it alone

1. Open the app in a normal window (seller) and a private window (buyer), both at http://localhost:8000.
2. In each, open the Account tab and register (handle, name, password, language, state and district).
3. Seller: in Talk, say or type "I want to sell 500 kg of tomatoes at 22 rupees per kg", then tap Approve on the card.
4. Buyer: say or type "I need 300 kg of tomatoes, find a seller", or use Deals → Find sellers. Tap New offer, set a price and tap Approve.
5. Seller: Deals → Accept → Approve. Buyer: Deals → Approve. Both can open the receipt.

## Develop

Backend (needs Python 3.11 and [uv](https://docs.astral.sh/uv/)) and frontend (needs Node 22):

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

To run without Docker, start `llama-server` from llama.cpp on port 8080 with the GGUF file (the flags used are in `docker-compose.yml`), then run `uv run uvicorn app.api.app:app --port 8000` in `backend/`. Set `MODELS_DIR` to a folder laid out like the Docker models volume (`llm/`, `asr/small/`, `asr/turbo/`, `tts/<language>/`). The app downloads missing models into it on start.

Browser tests need the app running. Make the synthetic microphone file with `python scripts/make_fake_mic.py frontend/tests/e2e/tomato_price_en.wav`, set the environment variable `FAKE_MIC_WAV` to its absolute path, and run `npm run e2e` in `frontend/`.

Scripts: `scripts/build_snapshot.py` (dated Agmarknet snapshot), `scripts/build_lock.py` (model lock file), `scripts/eval_planner.py` (planner test phrases).

## Demo and deck

- `docs/deck/MandiVoice_pitch_deck.pdf`: the pitch deck (PDF with selectable text).
- `docs/DEMO_SCRIPT.md`: the script for the demo video.

## Specs and docs

- `.kiro/specs/voice-to-deal/`: requirements, design and task list.
- `docs/`: product, architecture, decisions, test plan with run logs, model evaluation, hackathon compliance, reviews.

## Credits and data

Prices: Agmarknet, Government of India, under the Government Open Data License - India, read through the public mirror `api.dharun.dev`. Models, voices and libraries and their licences are listed in `THIRD_PARTY_NOTICES.md`.
