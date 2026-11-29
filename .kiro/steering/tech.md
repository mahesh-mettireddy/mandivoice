# MandiVoice — Technology Steering

## Architecture (frozen)
Modular monolith plus one sidecar. Two containers at most.
- `app`: React SPA (compiled) + FastAPI + voice + LangGraph agent + tools + SQLite.
- `llm`: llama.cpp server running Qwen3-1.7B Q4_K_M.
No Redis, PostgreSQL, Kubernetes, extra MCP servers, vector databases or extra services.

## Stack
| Layer | Choice | Notes |
|---|---|---|
| Frontend | React 19, TypeScript (5.x line), Vite 8, Tailwind 4 | latest on npm 2026-11-29 were react 19.3.1, vite 8.4.0, tailwindcss 4.3.5, typescript 7.0.2. Do not adopt TypeScript 7.x under deadline unless ESLint and Vite plugins are confirmed compatible. |
| Backend | Python 3.11, FastAPI, Pydantic v2, httpx | lock with `uv`; PyPI latest on 2026-11-29: fastapi 0.165.0, pydantic 2.14.4, httpx 0.29.0, uvicorn 0.55.0 |
| Agent | LangGraph + `langgraph-checkpoint-sqlite` | latest 1.2.24 and 3.1.3. Plain-loop fallback behind `AgentRuntime` (ADR-003). |
| LLM runtime | llama.cpp server image `ghcr.io/ggml-org/llama.cpp:server-v1.1.0` pinned by digest | structured output via `json_schema`; thinking off |
| LLM | `ggml-org/Qwen3-1.7B-GGUF` Q4_K_M, Apache-2.0 | pinned revision `daeb8e2d…`, sha256 `d2387ca2…` |
| ASR | `Systran/faster-whisper-small` (MIT), CPU INT8; Base fallback | faster-whisper 1.2.1 |
| TTS | `sulabhkatiyar/indic-tiny-tts-<lang>` via ONNX Runtime (CC-BY-4.0); eSpeak NG for Urdu | pinned per-language revisions |
| DB | SQLite WAL (`app.db`), FTS5; `checkpoints.db` for LangGraph | |
| Tests | pytest, hypothesis (property tests), Playwright | |
| Deploy | Docker Compose | `docker compose up` from a fresh clone |

Versions above are research results, not an install-tested lock. TASK-0.2 produces the real lockfiles.

## Commands (fill in as implemented)
- Backend tests: `uv run pytest -q`
- Lint and types: `uv run ruff check . && uv run mypy backend/app/domain backend/app/tools --strict`
- Frontend: `npm ci && npm run build && npx tsc --noEmit`
- Start everything: `docker compose up`
- Language evaluation: `uv run python scripts/eval_language.py --lang te`
- Snapshot: `uv run python scripts/build_snapshot.py`
- Never run long-lived servers from an agent shell; ask the user to run them.

## Data sources
1. `https://api.dharun.dev/v1/mandi` (keyless, Agmarknet mirror, 600 units/min/address, last 30 days).
2. Local observation cache. 3. Bundled dated snapshot (imported into the cache as `snapshot`). 4. Explicit "unavailable".
(P2: official data.gov.in API tried first when `DATA_GOV_IN_API_KEY` is set.)
Licence: Government Open Data License - India. Keep attribution.

## Hard constraints
- Everything works with no API key, no `.env`, no GPU, no manual model install.
- Models download anonymously from pinned revisions with SHA-256 verification and bounded retries.
- The `llm` port is never published to the host.
