# Third-party notices

MandiVoice is licensed under Apache-2.0 (see `LICENSE`). It uses the following third-party models, data and software. Each keeps its own licence.

## Models (downloaded at first start, never committed)

| Component | Source | Licence | Notes |
|---|---|---|---|
| Qwen3-1.7B (Q4_K_M GGUF) | `ggml-org/Qwen3-1.7B-GGUF`, revision `daeb8e2d528a760970442092f6bf1e55c3b659eb` | Apache-2.0 | Original model by Alibaba Cloud (Qwen team). Quantised by ggml-org. |
| faster-whisper-small | `Systran/faster-whisper-small`, revision `536b0662742c02347bc0e980a01041f333bce120` | MIT | CTranslate2 conversion of OpenAI Whisper small (MIT). |
| Indic Tiny TTS (English, Hindi, Telugu) | `sulabhkatiyar/indic-tiny-tts-<language>`, revisions in `models.lock.json` | CC-BY-4.0 | **Attribution required.** Voices trained on AI4Bharat Rasa (CC-BY-4.0). Vocoder: Vocos (MIT). Acoustic design: Matcha-TTS (MIT). Number tables: indic-numtowords (MIT). Licence texts ship inside each model folder (`LICENSE.md`, `vendor/*/LICENSE`, `textnorm/LICENSE-indic_numtowords`). |

## Runtime

| Component | Licence |
|---|---|
| llama.cpp server (`ghcr.io/ggml-org/llama.cpp:server-v1.1.0`) | MIT |
| CTranslate2 | MIT |
| ONNX Runtime | MIT |

## Data

| Dataset | Licence | Notes |
|---|---|---|
| Agmarknet daily wholesale mandi prices, Government of India | Government Open Data License - India (GODL-India) | Read through the public mirror `api.dharun.dev`. Attribution is shown on every price card. The bundled dated snapshot in `data/snapshots/` is a copy of the same data, with its date and SHA-256 in `manifest.json`. Prices are reference reports, not buyer offers. |

## Libraries

Backend (exact versions in `backend/uv.lock`): FastAPI, Starlette, Uvicorn, Pydantic, httpx, argon2-cffi, python-multipart, PyYAML, faster-whisper, NumPy, soundfile, huggingface_hub (BSD, MIT or Apache-2.0).

Frontend (exact versions in `frontend/package-lock.json`): React and React DOM (MIT), Vite (MIT), Tailwind CSS (MIT), TypeScript (Apache-2.0).

Fonts: Bricolage Grotesque, Noto Sans, Noto Sans Devanagari, Noto Sans Telugu through `@fontsource` (SIL Open Font License 1.1).

## Not used

Hosted AI services are not used by default. `GEMINI_API_KEY` is optional and off unless set.
