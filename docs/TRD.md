# Technical Requirements Document

Authority: `.kiro/specs/voice-to-deal/design.md` and `.kiro/steering/tech.md`. This file lists versions, interfaces and environment facts.

## 1. Runtime topology
Two containers: `app` (port 8000) and `llm` (internal 8080). Volumes: `mandi-data` (SQLite and caches), `models` (GGUF, Whisper, TTS, `state.json`). See design §14.

## 2. Interfaces (Python protocols)
| Interface | Methods | Implementations |
|---|---|---|
| `MarketProvider` | `fetch(query) -> list[PriceRecord]` | `DharunProvider` (P0); `DataGovProvider` (P2); snapshot rows are imported into `ObservationCache` with `origin='snapshot'` |
| `LLMProvider` | `plan(messages, json_schema) -> str` | `LlamaCppProvider`; `GeminiProvider` (P2) |
| `AsrProvider` | `transcribe(audio, lang) -> Transcript` | `FasterWhisperProvider` |
| `TtsProvider` | `synthesize(text, lang, voice) -> bytes` | `IndicTinyOnnxProvider`, `EspeakProvider` |
| `AgentRuntime` | `run_turn(ctx, input) -> TurnResult` | `LangGraphRuntime`, `PlainLoopRuntime` |
| `Clock` | `now()` | `SystemClock` (IST aware), `FixedClock` in tests |

## 3. Dependency versions (research snapshot 2026-11-29; to be locked in TASK-0.2)
| Package | Latest seen | Notes |
|---|---|---|
| Python | 3.11 (image `python:3.11-slim-bookworm@sha256:ef56ae98…`) | |
| fastapi | 0.165.0 | |
| uvicorn | 0.55.0 | |
| pydantic | 2.14.4 | |
| httpx | 0.29.0 | |
| langgraph | 1.2.24 | |
| langgraph-checkpoint-sqlite | 3.1.3 | |
| faster-whisper | 1.2.1 | pulls `av` and `ctranslate2`; `av` 19.x needs Python ≥ 3.12, so Python 3.11 will resolve an older `av` (A) |
| ctranslate2 | 4.9.1 | wheel availability for arm64 on 3.11 (A) |
| onnxruntime | 1.32.0 | |
| argon2-cffi | 25.1.0 | |
| huggingface_hub | 2.5.0 | |
| python-multipart | 0.0.34 | |
| numpy | resolver choice on 3.11 | 2.5.5 requires ≥ 3.12 |
| pytest, hypothesis, ruff, mypy | lock at install | |
| Node | LTS line v26.13.1 seen; build image to choose | Vite 8 needs ^20.19 or ≥ 22.12 |
| react / vite / tailwindcss | 19.3.1 / 8.4.0 / 4.3.5 | |
| typescript | use 5.x line | 7.0.2 is latest; compatibility unverified |
| @playwright/test | 1.65.1 | |
| llama.cpp server image | `server-v1.1.0@sha256:ce3817b5…` | digest verified; not run |

## 4. Resource model
See `MODEL_EVALUATION.md` §6. Disk for models ≈ 2.0 GB by file sizes. RAM, image sizes and timings are **not measured**. Working assumption: 8 GB host RAM, 4 CPU cores, 10 GB free disk. TASK-5.4 replaces assumptions with measurements.

## 5. Network
First run needs HTTPS access to `huggingface.co` (model files, and its CDN), `ghcr.io` (llama.cpp image), Docker Hub (base images), PyPI/npm during build, and `api.dharun.dev` at runtime. After models are cached, only market data needs the network; with no network the app serves cached/snapshot data labelled with their dates. This offline behavior is untested.

## 6. Build
`backend/Dockerfile` multi-stage: Node stage builds `frontend/`; Python stage installs locked deps, installs `espeak-ng` via apt, copies the SPA build and `data/snapshots`. Non-root user. No models baked in.

## 7. Configuration
Environment variables in design §14.3. All optional.

## 8. Compatibility
Chromium browsers and Safari recent versions for the UI; microphone needs HTTPS or localhost. Phones must use a TLS-terminated URL (P2 deployment) or a TLS tunnel. Desktop `localhost:8000` is the primary demo target.
