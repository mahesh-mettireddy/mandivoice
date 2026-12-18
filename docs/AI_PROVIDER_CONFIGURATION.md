# AI Provider Configuration Guide

MandiVoice runs cleanly with **zero external AI credentials** by default, and lets you opt in to your own API key (BYOK) or a local Ollama server behind a strict provider abstraction (`backend/adapters/ai_provider.py`).

There is **no silent paid fallback**. `ALLOW_PAID_PROVIDERS` defaults to `false`.

---

## Operating Modes Summary

| `AI_PROVIDER` | Mode | External calls? | API key required? | Voice support | Typical use |
|---|---|---|---|---|---|
| `offline` *(default)* | `OFFLINE_DEMO` | **None** | No | Text (deterministic workflows) | Zero-cost demo, evaluation, CI, offline use |
| `gemini` | `GEMINI_BYOK` | Google AI Studio Developer API | Yes (`GEMINI_API_KEY`) | Native Gemini Live audio (EN/HI/TE) + text tool calling | Interactive voice & natural conversation with your own key |
| `ollama` | `OLLAMA_LOCAL` | Local Ollama server only | No | Text only (no multilingual Live speech) | Fully local LLM experimentation |
| `vertex` *(legacy)* | `VERTEX_LEGACY` | Vertex AI + Cloud Speech | GCP ADC + `ALLOW_PAID_PROVIDERS=true` | Legacy hackathon cloud path | Archived reference only |

---

## Mode A — Offline Demo (Default)

```env
AI_PROVIDER=offline
ALLOW_PAID_PROVIDERS=false
```

- Zero runtime HTTP or WebSocket calls to any external AI provider.
- Deterministic structured Wishu engine executes every core workflow (market lookups from the bundled 5,700-row snapshot, seller drafts, buyer goals, procurement allocation, offers, counteroffers, bilateral approvals, immutable receipts, and history).
- The UI displays an explicit **`Offline demo · simulated, no external AI`** badge so simulated/deterministic behavior is never confused with live model inference.

---

## Mode B — Gemini Developer API (BYOK)

Bring Your Own Key from Google AI Studio — **no Google Cloud project, CLI, service account, or credit card required** when using an unbilled AI Studio free-tier project.

### 1. Create a key

1. Visit **https://aistudio.google.com/apikey**.
2. Create an API key inside a **new project with no billing account linked** if you want to stay on the free tier.
3. Review Google's current free-tier limits and data-usage terms (free-tier API requests may be reviewed to improve Google products; do not send sensitive personal data).

### 2. Configure `.env`

```env
AI_PROVIDER=gemini
ALLOW_PAID_PROVIDERS=false

GEMINI_API_KEY=your-aistudio-key-here
GEMINI_TEXT_MODEL=gemini-2.5-flash-lite
GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025

VOICE_SESSION_MAX_MINUTES=10
MAX_AI_REQUESTS_PER_MINUTE=30
MAX_OUTPUT_TOKENS=1024
```

Then restart the app:

```bash
docker compose up -d app
```

### Verified Model Identifiers (Google AI Studio Developer API)

| Setting | Default | Notes |
|---|---|---|
| `GEMINI_TEXT_MODEL` | `gemini-2.5-flash-lite` | Fast structured tool calling (`functionDeclarations` + persistent PostgreSQL memory). Free tier available on unbilled AI Studio projects; rate limits apply. `gemini-2.5-flash` is also configurable. |
| `GEMINI_LIVE_MODEL` | `gemini-2.5-flash-native-audio-preview-12-2025` | Bidirectional WebSocket native 24 kHz audio (`Talk live with Wishu`) with barge-in, automatic activity detection, English/Hindi/Telugu, and direct tool calling. |

> **Important honesty note:** MandiVoice cannot programmatically inspect an API key's billing tier from the key string alone. Stay on an unbilled Google AI Studio project if you want free-tier usage. Check current model availability and quotas in AI Studio if Google updates preview model IDs.

### Error Handling & Quota Protection

- API keys travel exclusively in the **`x-goog-api-key` HTTP header** (never in query strings, logs, or frontend bundles).
- If `GEMINI_API_KEY` is blank, MandiVoice stays in `offline` mode and exposes `ai_status: "MISSING_KEY"`.
- HTTP `401`/`403` → `INVALID_KEY` (readable message directing you to check `.env`).
- HTTP `404` → `MODEL_UNAVAILABLE` (check `GEMINI_TEXT_MODEL` / `GEMINI_LIVE_MODEL`).
- HTTP `429` → `QUOTA_EXHAUSTED` or `RATE_LIMIT` (no retry loop, no paid fallback).
- Per-actor sliding window (`MAX_AI_REQUESTS_PER_MINUTE`, default `30`, clamped `1..120`).
- Live WebSocket sessions time out after `VOICE_SESSION_MAX_MINUTES` (default `10`, clamped `1..30`).

---

## Mode C — Optional Local Ollama (Text Only)

If you run [Ollama](https://ollama.com) locally with a tool-calling model (for example `qwen2.5:7b`):

```env
AI_PROVIDER=ollama
ALLOW_PAID_PROVIDERS=false
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=qwen2.5:7b
```

- Shares the exact same `agent_tools.py` registry and PostgreSQL `conversation_memory` table as Gemini.
- **No external cloud calls and zero automatic model downloads** — install and pull your chosen model manually (e.g., `ollama pull qwen2.5:7b`).
- **Text only** — local models do **not** provide equivalent real-time multilingual native speech (English/Hindi/Telugu Live audio requires `AI_PROVIDER=gemini`).
- If Ollama is unreachable or the model is missing, Wishu reports `UNAVAILABLE` / `MODEL_UNAVAILABLE` cleanly without falling back to any paid API.

---

## Security Guarantees Across All Modes

1. **Human-only commercial authority:** No model (offline, Gemini, or Ollama) can publish a listing, submit/counter an offer, approve a proposal, or commit an agreement. Every consequential action produces a server-verified `ReviewCard` requiring explicit human approval.
2. **Deterministic domain validation:** Whole-kg quantities, integer-paise currency, revision/version checks, idempotency keys, and owner-scoped queries are enforced by the backend & PostgreSQL regardless of model output.
3. **Private data boundaries:** Buyer budget caps and private conversation memory are never exposed to counterparties.
4. **No secret leakage:** Keys remain strictly server-side inside container environment variables; never exposed to `VITE_*` frontend builds, browser responses, or application logs.
