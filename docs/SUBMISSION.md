# Submission text (copy and paste)

Fill in the three `[[...]]` fields yourself: the video URL, your team details, and the Wispr Flow sentence. Everything else matches what was run and recorded (README, `docs/TEST_PLAN.md`, `docs/MODEL_EVALUATION.md`).

---

## Links

- **GitHub repository:** https://github.com/mahesh-mettireddy/mandivoice
- **Demo video (YouTube):** [[paste your YouTube URL]]
- **Pitch deck (PDF):** https://github.com/mahesh-mettireddy/mandivoice/blob/main/docs/deck/MandiVoice_pitch_deck.pdf
- **Licence:** Apache-2.0

## Project name

MandiVoice

## Track

Livelihoods and Small Business

## Tagline (one line)

Ask the mandi price in your language by voice, then agree a fair trade that is recorded only when both people approve the same terms.

## Short description (about 50 words)

MandiVoice is a voice-first market assistant for Indian farmers and small traders. You speak or type in English, Hindi or Telugu. It shows reported Agmarknet mandi prices with source and date, drafts a listing or buying need, finds a counterparty, and records a trade only after both people approve identical terms.

## Full description

**Problem.** Small growers usually learn the price of their crop from the buyer. The official wholesale prices (Agmarknet, Government of India) are published on websites built for reading and typing, mostly in English.

**Solution.** MandiVoice lets a user ask by voice, in their language, "what is the tomato price in Hyderabad?" and get a card with the reported wholesale price per kg, the price range across markets, the report date, freshness and the source. The same user can then list a crop for sale or post a buying need. A buyer finds the listing and sends an offer, and the two can counteroffer. A trade is recorded only after both people tap Approve on identical terms. Stock goes down and both get the same receipt.

**How it works.**
- One `docker compose up` starts two containers: the app (React, FastAPI, speech, SQLite) and a llama.cpp server running Qwen3-1.7B on the CPU. No API key, no GPU, no cloud AI, no manual model install. Models download from pinned revisions and are checked by hash.
- Speech in: faster-whisper (small for English, large-v3-turbo for Hindi and Telugu). Speech out: Indic Tiny TTS through ONNX Runtime. No audio is stored.
- Agent design: code first works out which actions this user may take now. The model answers with two words, a goal and one allowed action, constrained by a grammar. Code, not the model, builds every argument from the user's words and the database, and a validator checks them. A clear price question skips the model and goes straight to the read-only price tool.
- Safety: the model never sees user ids, other users' data or phone numbers, and it cannot execute anything. Every write step (publish, offer, counteroffer, accept, cancel) becomes an approval card with exact terms. Trade terms are bound by a hash, so any change is rejected. The final commit is one database transaction, with an append-only audit log. Money is stored as integer paise and quantity as integer grams.
- Prices: Agmarknet data through a public keyless mirror, then a local cache, then a bundled dated snapshot, then an honest "unavailable". The app holds no fabricated prices, users or offers; an empty marketplace says so.

**What was run (2026-11-30, one 4-core laptop, Docker VM 3.8 GB).**
- 126 backend tests pass. Lint and strict type checks pass. 14 of 14 browser tests pass on the final UI, including a two-user demo rehearsal: Telugu seller, Hindi buyer, 300 kg at ₹20/kg, total ₹6,000, stock 500 → 200 kg, receipt for both.
- Planner on 35 held-out phrases in three languages: 31 correct actions and 31 correct goals.
- Latency: a clear price question takes about 1 s through the API (median 0.93 s). A model step has a median of 5.1 s per call on the CPU (down from 9.4 s).

**Honest limits.**
- No language is verified with human speakers. English, Hindi and Telugu are experimental, and Hindi and Telugu speech were tested with synthetic audio only. Nine more languages are listed as not available.
- Out of scope: payments, transport, legal contracts, identity checks and notifications.
- Tested on one machine only.

## Built with

React 19, TypeScript, Vite, Tailwind CSS, Python 3.11, FastAPI, Pydantic v2, SQLite, llama.cpp, Qwen3-1.7B (GGUF Q4_K_M), faster-whisper, ONNX Runtime, Indic Tiny TTS, Docker Compose, Playwright, pytest. Data: Agmarknet (Government Open Data License – India).

## How to run (for judges)

```
git clone https://github.com/mahesh-mettireddy/mandivoice
cd mandivoice
docker compose up
```

Open http://localhost:8000 and wait for "Ready · Tap and speak". The first start downloads about 3.6 GB of models, then loading takes about 5 minutes on a 4-core laptop. Give Docker 6 GB of memory if you can. Full notes are in the README.

## Wispr Flow usage

[[Write one or two true sentences, for example: "I used Wispr Flow to dictate the requirements, design prompts and coding instructions for this project. Screenshots of my Wispr Flow history from 29–30 November 2026 are attached."]] Attach your dated Wispr Flow screenshots.

## Team

[[Your name(s), email, and role(s)]]

---

## YouTube upload

**Title:** MandiVoice: voice-first mandi prices and two-key fair trades (Scaler × Wispr Flow hackathon)

**Visibility:** Public or Unlisted.

**Description:**

MandiVoice is a voice-first market assistant for Indian farmers and small traders, built for the Scaler × Wispr Flow hackathon (Livelihoods and Small Business).

In this demo:
- An English voice question gets the reported Agmarknet tomato price in Hyderabad, with source and date.
- A Telugu-speaking seller lists 500 kg of tomato.
- A Hindi-speaking buyer finds it and offers ₹20/kg for 300 kg.
- Both approve identical terms (two-key approval). The trade is recorded, stock drops to 200 kg, and both get the same receipt.

It runs locally with one `docker compose up`: a local Qwen3-1.7B model on the CPU, Whisper speech recognition and Indic text-to-speech. No API key, no GPU, no cloud AI. English, Hindi and Telugu are experimental, and no language has been validated with human speakers yet.

Code (Apache-2.0): https://github.com/mahesh-mettireddy/mandivoice
Price data: Agmarknet, Government of India (Government Open Data License – India).

**Tags:** MandiVoice, voice AI, agriculture, farmers, India, Agmarknet, Qwen3, Whisper, llama.cpp, hackathon, Wispr Flow
