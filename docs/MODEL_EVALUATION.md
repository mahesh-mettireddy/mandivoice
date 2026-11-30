# Model and Data-Source Evaluation

Authority: `.kiro/specs/voice-to-deal/design.md` §9, §10, §14.2, §17. This file records **evidence**. Sections 1–3 are desk research done on 2026-11-29 (documentation reads and HTTP checks, no model was executed). Sections 4–5 are empty result tables to be filled by spikes and evaluation runs. Nothing in this file is a benchmark result.

## 1. Legend
- **V** = verified on 2026-11-29 by reading the cited page or API, or by an HTTP request from the dev machine.
- **A** = assumption not yet verified.
- **NOT RUN** = no execution happened.

## 2. Verified facts

### 2.1 Models

| Item | Fact | Source | Status |
|---|---|---|---|
| Qwen3-1.7B GGUF (`ggml-org/Qwen3-1.7B-GGUF`) | Not gated. License apache-2.0. Files: `Qwen3-1.7B-Q4_K_M.gguf` (1,282,439,264 B), Q8_0, f16. Repo sha `daeb8e2d528a760970442092f6bf1e55c3b659eb`. LFS sha256 of Q4_K_M `d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5`. Pinned-revision download URL answers HTTP 200 without a token. | HF API `api/models/ggml-org/Qwen3-1.7B-GGUF`, HEAD request | V |
| Qwen3-1.7B capabilities | 28 layers, 32,768 context, claims 100+ languages and agent/tool capability, thinking and non-thinking modes. Recommends presence_penalty 1.5 against endless repetition. | `huggingface.co/Qwen/Qwen3-1.7B` model card | V (vendor claim; quality in te/hi **A**) |
| faster-whisper-small (`Systran/faster-whisper-small`) | Not gated. License MIT. CTranslate2 FP16 weights `model.bin` 483,546,902 B, sha256 `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`, repo sha `536b0662742c02347bc0e980a01041f333bce120`. Compute type can be changed at load. HTTP 200 anonymous for model.bin, config.json, tokenizer.json, vocabulary.txt. | HF API, HEAD | V |
| faster-whisper-base | MIT, `model.bin` 145,217,532 B. Repo sha `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`. File sha256 not recorded; the lock generator (TASK-2.1) reads it from the Hub API. | HF API, HEAD | V (file hash not recorded) |
| Whisper language coverage | The Hub tags of `Systran/faster-whisper-small` list all 12 target codes (`en hi te ta kn ml mr bn gu pa as ur`). A tag shows a language token exists, not accuracy. | HF API tags, checked 2026-11-29 | V (tokens) |
| Whisper on Dravidian languages | Literature reports higher WER for Tamil, Telugu, Kannada than for Hindi/Bengali (arXiv 2606.09535, read in full). Script collapse for Whisper large-v3 is reported on Telugu (arXiv 2605.03073, search snippet only) and on Malayalam (arXiv 2604.08786, which does **not** test Telugu; a Goldfish reviewer read it). Third-party model cards (a LoRA-adapted Whisper Small, `eulogik/polywhisper`) reported Telugu FLEURS WER near 100 % for their baseline, as relayed by a reviewer and **not re-checked by me**. No number for stock faster-whisper Small INT8 on our domain phrases exists. | papers and cards as listed | V (qualitative) / numbers **A** |
| Indic Tiny TTS | Collection has models for hi, ta, bn, te, ml, gu, pa, kn, mr, as, **or (Odia)**, en. **No Urdu model.** Each repo license cc-by-4.0, not gated, 22.5 M params, 24 kHz. ONNX path needs only ONNX Runtime and NumPy. | HF collection page, HF API per repo | V |
| TTS revisions (shas) | hi `1fb1b108…`, ta `c3a32ece…`, bn `a6bb9289…`, te `fb552545…`, ml `720f4f4a…`, gu `9d5f657f…`, pa `3b206aa5…`, kn `73714eb0…`, mr `8774bf29…`, as `267ed24c…`, or `cc5e9036…`, en `eea5d4a5…` (full shas via the Hub API; the generator in TASK-2.1 writes them to `models.lock.json`) | HF API | V |
| Telugu TTS files | `onnx/text_encoder.onnx` 17,692,254 B sha256 `728d9c25…3839`; `onnx/flow_decoder.onnx` 19,169,253 B sha256 `a523c39f…c40d`; `onnx/vocoder.onnx` 54,150,036 B sha256 `44d36238…f353`. Total about 91 MB. Pinned `resolve` URL answers 200. | HF API tree, HEAD | V |
| Telugu TTS behavior | Telugu script only; Latin words skipped with a warning; whole numbers spoken in Telugu; decimals, percentages and currency symbols are not converted and are skipped; times and phone numbers not read correctly. Reported CER 1.99 % on 100 FLORES-200 sentences and 4.66 % on 300 held-out sentences (measured by the author with an IndicConformer recognizer on news/held-out sentences, not on spoken prices); 7× real time on one x86 thread (4 vCPU Xeon) with PyTorch per the card table, by the author, not by us. Our ONNX path is unmeasured. Female voice has stretched sounds in 31 of 150 test sentences. | Telugu model card | V (author claims; our result NOT RUN) |
| TTS other languages | Behavior of hi/en number handling assumed alike. | — | **A** |
| TTS code packaging | The language repos contain a Python package `indic_tiny_tts`; loaded by adding the snapshot folder to `sys.path` or `pip install ./folder`. Module-name collision across languages untested. | Telugu model card | V (usage) / **A** (collision) |
| TTS credits | Voices trained on AI4Bharat Rasa (CC-BY-4.0); vocoder Vocos weights (MIT); Matcha-TTS design (MIT); number tables from indic-numtowords (MIT). Attribution required. | Telugu model card §Licence | V |
| eSpeak NG | Language list includes `ur` (Urdu), `as`, `bn`, `gu`, `hi`, `kn`, `ml`, `mr`, `pa`, `ta`, `te`. Quality not evaluated. GPL-licensed project; call as a subprocess. | espeak-ng `docs/languages.md` | V (list) |

### 2.2 Runtime and libraries

| Item | Fact | Source | Status |
|---|---|---|---|
| llama.cpp server image | Latest release tag `v1.1.0` (2026-11-26). Image tag `ghcr.io/ggml-org/llama.cpp:server-v1.1.0` exists (HTTP 200 on the manifest, checked twice on 2026-11-29); index digest `sha256:ce3817b50dae557848c3a5b7df6264f25b08792c9fc39d35b4e67e1d19b15b20`; platforms amd64 (`24ce669f…`), arm64 (`b1193d7b…`), s390x. A rolling `server` tag also exists with a different digest. A reviewer claimed no `server-v*` tag exists; the registry response contradicts that. **Image not pulled or run.** | GHCR registry API | V (existence) |
| llama-server flags | `--json-schema`/request `json_schema`, `--jinja`, `--reasoning [on\|off\|auto]`, `--reasoning-budget`, `-np`, `-c`, `-m`, `-mu`, `-hf`, `GET /health`. The README says `/health` is exempt from sleep timers. | llama.cpp `tools/server/README.md` (master) | V (docs) |
| Image internals | `/bin/sh`, `/app/llama-server`, curl presence | — | **A** |
| PyPI latest (2026-11-29) | faster-whisper 1.2.1; ctranslate2 4.9.1; langgraph 1.2.24; langgraph-checkpoint-sqlite 3.1.3; fastapi 0.165.0; uvicorn 0.55.0; pydantic 2.14.4; httpx 0.29.0; onnxruntime 1.32.0; argon2-cffi 25.1.0; huggingface_hub 2.5.0; python-multipart 0.0.34. `av` 19.0.2 and `numpy` 2.5.5 require Python ≥ 3.12, so under Python 3.11 the resolver will pick older releases; the lock must be generated on 3.11. | PyPI JSON API | V (versions) / **A** (install-compatible set) |
| npm latest | react 19.3.1, vite 8.4.0 (Node ^20.19 or ≥22.12), tailwindcss 4.3.5, typescript 7.0.2, @playwright/test 1.65.1, @vitejs/plugin-react 6.3.0. Node LTS line on 2026-11-29: v26.13.1 "Lithium". | npm registry, nodejs.org | V |
| Base images | `python:3.11-slim-bookworm` digest `sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1` (updated 2026-11-24). Node build image tag and digest to be chosen in TASK-0.2. | Docker Hub API | V |
| LangGraph | `interrupt()`/`Command(resume=…)` and checkpointers are documented. We do not use `interrupt()` for approvals (ADR-001). | docs.langchain.com | V (docs) |
| Browser microphone | `getUserMedia` works only in secure contexts: HTTPS, `file:`, or localhost. | MDN | V |
| Docker on dev machine | `docker` and `docker compose` **not found** on the Windows machine used for this research. | local shell | V (negative) |

### 2.3 Market data

| Item | Fact | Status |
|---|---|---|
| `api.dharun.dev/v1/mandi` | Keyless. HTTP 200 on `?commodity=Tomato&state=Telangana&limit=1000`: 11 rows (Hyderabad district 3, Ranga Reddy 3, Khammam 2, Medchal Malkajgiri 1, Nagarkurnool 1, Siddipet 1), all dated 2026-11-29. Fields `date,state,district,market,commodity,variety,grade,min_price,max_price,modal_price`; unit rupees per quintal. `meta.source` gives name, URL, licence "Government Open Data License - India", version, retrieved timestamp, attribution. Headers: `ratelimit-limit: 600`, `Cache-Control: public, max-age=1800`. Keeps the last 30 days, refreshed every 3 hours (per its docs). Unknown commodity or out-of-range date returns HTTP 200, empty `data`, explanatory note. Tomato rows in Hyderabad (Rythu Bazar Erragadda, Falaknuma, Mehdipatnam) all reported min = max = modal = 1800. `/v1/mandi/commodities?state=Telangana` returned 38 commodities. | V (observed once) |
| Operator risk | A single third-party API. No SLA or terms for the wrapper were found beyond the docs page. Provenance to data.gov.in is stated by the API. | V / risk |
| Data semantics | The three Hyderabad "Rythu Bazar" tomato rows had min = max = modal. Rythu Bazars are farmers' markets; whether their prices are administered was **not verified**. The product calls them "reported market prices". | V (observation) / **A** (meaning) |
| `api.data.gov.in/resource/9ef84268-…` | Without key: HTTP 400 `Authorization field missing`. Resource metadata (obtained with a publicly documented sample key) reports `updated_date` 2026-11-29T11:00:42Z, org Ministry of Agriculture and Farmers Welfare, fields state, district, market, commodity, variety, grade, arrival_date, min/max/modal price. The sample key is not suitable as a product dependency and is not used in the design. | V |

### 2.4 Elephant-Goldfish Model
- Repo `google/elephant-goldfish-model` (Apache-2.0, "not an officially supported Google product"). Roles: Elephant keeps context and drafts; Goldfish reviewers read the document and referenced sources without the earlier conversation; the human decides. Skills: brainstorm, draft, review (five stages: zoom-out + inventive catalyst, comprehension, critic, intermediate zoom-out, implementation readiness), review-loop, resolve, bootstrap, drift report, lite. Personas live in `agents/*.md`, rubrics in `resources/document_standards/*.md`. Reviews require fresh subagent contexts; without them EGM stops. Documented host-instruction leakage into reviewer context for Codex and Antigravity (issue #237). **Kiro is not in EGM's supported-harness list.** How it was applied here: `docs/reviews/EGM_REVIEW.md`. V.

## 3. Candidate comparison and decisions

| Role | Chosen | Alternatives considered | Reason / evidence | Reopen if |
|---|---|---|---|---|
| LLM | Qwen3-1.7B Q4_K_M | Qwen3-4B (more capable, larger; size and license not verified here); Gemma/Llama (gated licences on HF, conflicts with anonymous download); Gemini API (needs key) | Apache-2.0, anonymous, 1.28 GB, supports JSON-schema decoding via llama.cpp | S-01 shows < 90 % valid structured output or unusable Telugu/Hindi slot extraction |
| ASR | faster-whisper Small INT8 | Base (weaker); Medium / large-v3-turbo (heavier; sizes and CPU latency **not verified here**); AI4Bharat IndicConformer (used by the Telugu TTS author as an evaluator; its size and runtime requirements were **not verified here**, so it is not rejected on evidence, only deferred) | Matches the frozen stack; MIT; covers all 12 language tokens | S-02 shows Telugu or Hindi phrases not recognized: then Telugu is text-first, or reopen this row with measured alternatives |
| TTS | Indic Tiny TTS ONNX | eSpeak NG only; Piper voices (not all languages); IndicF5 (350 M, heavy) | ~91 MB per language, CPU, CC-BY-4.0, 11 of 12 targets covered | S-04 fails to load or numbers unusable |
| Urdu TTS | eSpeak NG `ur` | none | No Urdu model in the collection | a better open Urdu model is found |
| Market data | `api.dharun.dev` then cache then snapshot | Official API (key required) | keyless, verified live | provider outage or terms issue |

I did not find a newer lightweight alternative that is demonstrably better without adding deployment complexity; no alternative was benchmarked.

## 4. Spike results

| Spike | Date | Machine (CPU, RAM, OS) | Result | Decision |
|---|---|---|---|---|
| S-01 LLM structured output | 2026-11-29 | i5-8250U 4C/8T, 7.9 GB, Windows 11, llama.cpp b12845 `-t 4` | JSON valid 10/10. Held-out planner set (`scripts/eval_planner.py`, 35 phrases en/hi/te): action 30/35, goal 33/35. About 6 s per planner call; 3.4 s when the prompt prefix is cached. RSS not recorded. | Keep Qwen3-1.7B; loop guards added for the 5 misses. |
| S-02 ASR | 2026-11-29 and 2026-11-30 | i5-8250U 4C/8T, 7.9 GB, Windows 11, faster-whisper int8, 4 threads, app stopped (`scripts/asr_compare.py small turbo`) | **Synthetic audio only** (our TTS voices read 11 phrases; not human speech, so cleaner than a microphone). Whisper small: English 3/3 near-exact (similarity 0.97-1.00, 4-5 s each). Hindi 4/4 readable but wrong in places (city heard as "आदा बाद", "500" dropped; similarity 0.79-0.89, 4.6 s). Telugu 4/4 looping garbage rejected by the quality guard (similarity 0.05-0.14, 6.9 s). Whisper large-v3-turbo (CT2, MIT, rev `4df90f75`): English 3/3 (0.89-1.00); Hindi 4/4 (0.90-1.00, "500" kept, "20" written as the word "बीस"); Telugu 4/4 usable (0.72-0.90) with some wrong words, for example "500" came out as a different Telugu number word once. Turbo took 21-29 s per clip regardless of clip length (the encoder always reads a 30 s window); load 14 s. | `hi` and `te` now route to turbo (`ASR_ROUTES`), `en` stays on small. Hindi and Telugu speech stay `experimental`: no human speaker has been tested. The app shows the numbers it heard on low-confidence turns and every commitment still needs a tap on a card with the stored values. |
| S-03 market provider and snapshot | 2026-11-29 | same | `api.dharun.dev/v1/mandi` returned live rows (Hyderabad tomato: 3 markets, 18 Rs/kg, 2026-11-29). `scripts/build_snapshot.py` wrote 5,704 rows; import verified (5,704 observations, date 2026-11-29). | Provider chain: live, cache, snapshot, unavailable. |
| S-04 TTS | 2026-11-29 | same | en, hi, te voices run through ONNX Runtime at about 0.1 real-time factor. No native-speaker listening review has happened. | Neural TTS for en/hi/te; quality unreviewed. |
| S-05 Compose boot | see `HACKATHON_COMPLIANCE.md` run log | | | |
| S-06 LangGraph loop | not run | | LangGraph was not adopted (ADR-021). | Plain loop. |
| S-07 browser mic | NOT RUN | | browser/OS matrix | |

## 5. Language evaluation (to be filled; all NOT RUN)

| Language | Utterances | Qty+unit exact | Commodity | First tool | Corrections | TTS reviewer/date | UI reviewer/date | Status |
|---|---|---|---|---|---|---|---|---|
| English | 0 | – | – | – | – | – | – | unavailable |
| Hindi | 0 | – | – | – | – | – | – | unavailable |
| Telugu | 0 | – | – | – | – | – | – | unavailable |
| Other nine | 0 | – | – | – | – | – | – | unavailable |

Targets: R-LANG-02.1–02.6. Small samples give wide uncertainty; report counts, not just percentages.

## 6. Resource facts (estimates and measurements)

| Item | Value | Status |
|---|---|---|
| LLM weights | 1.28 GB | V (file size) |
| ASR Small weights | 0.48 GB | V |
| One TTS language | ~0.09 GB | V (Telugu) |
| Default first-run model download (LLM + ASR + en/hi/te TTS) | ≈ 1.28 + 0.48 + 3 × 0.09 ≈ 2.0 GB | estimate from file sizes; excludes images and Python wheels |
| Container image sizes | – | NOT MEASURED |
| RAM with all models loaded | – | NOT MEASURED; working assumption 8 GB host |
| First-start duration | – | NOT MEASURED |

## 7. Local latency check (2026-11-30)

Windows host with the existing CPU-only Docker stack. Docker reported a 3.758 GiB memory limit and the app reported constrained-memory mode.

| Check | Result |
|---|---:|
| Existing API, six typed price lookups via `scripts/latency_probe.py` | 7.5 s median, 6.5–27.4 s range |
| Updated API, three clear typed price lookups with warm market data | 0.069 s median, 0.052–0.164 s range |
| Synthetic English clip, transcription endpoint | 11.164 s elapsed, 8.307 s reported by ASR |
| Same transcript, updated agent turn | 0.104 s |
| Same reply, first synthesis in the isolated process | 7.269 s to return the WAV |

The baseline used the running app. The updated FastAPI routes ran in-process in the same container environment with an isolated SQLite database seeded from the tracked snapshot and market data primed by the market endpoint. The synthetic clip took 5.35 s to speak. The speech timings are one sample each and timings exclude recording time and browser audio playback. Hindi and Telugu model residency and spoken-number accuracy require separate measurement.

## 8. Planner latency work (2026-11-30, 19:40-20:05 IST)
Same machine, 3.76 GiB Docker VM, CPU only. `scripts/probe_llm.py` breaks one planner call into prompt reading (`prompt_ms`) and answer writing (`predicted_ms`) from llama-server's own timings. Four phrases per row, first call per format excluded (prompt-cache warm-up). Temporary server with `-c 8192 -np 2`.

| Server flags | Answer format | Median per call | Reading the new prompt tokens | Writing the answer |
|---|---|---:|---:|---:|
| `-t 4` (shipped before) | JSON schema, 14.5 tokens | 9.43 s | 6.07 s | 3.03 s |
| `-t 4` | compact grammar "goal action", 5 tokens | 6.11 s | 5.23 s | 0.81 s |
| `-t 4 -tb 8` | JSON schema | 8.53 s | 5.55 s | 2.94 s |
| `-t 4 -tb 8` (shipped now) | compact grammar | **5.10 s** | 4.26 s | 0.75 s |
| `-t 4 -tb 8 -fa on` | JSON schema | not measured: the prompt warm-up took 186 s instead of 89 s, so the run was stopped and flash attention was not adopted | | |

Findings:
- Every answer token costs a full decode step (about 0.2 s here), including the braces, quotes and key names a JSON schema forces. The compact grammar keeps the same closed word list but writes 5 tokens instead of 15.
- Prompt reading is the larger share: about 50 new tokens per turn take 4 to 6 s, although the 2.7k-token prefix is cached. `-tb 8` uses the VM's 8 logical CPUs for prompt reading.
- The compact prompt is also shorter (2,132 instead of 2,753 tokens), so the start-up warm-up fell from about 89 s to about 70 s.
- A first call after the app has used a lot of memory can read the model back from disk (one 36 s call in the baseline). With 6 GB or more for Docker this should not happen; that setting has not been measured.

After the change, on the shipped stack (`-c 4096 -np 1 -t 4 -tb 8`, compact answer):
- `scripts/eval_planner.py` (35 held-out phrases, in Docker): action 31/35, goal 31/35, p50 5.05 s, max 11.5 s. The previous Docker run with JSON answers was action 29/35, goal 32/35, p50 6.6 s.
- Typed turns through the API: clear price questions (code calls the price tool, no model step) 0.84 to 1.72 s, median 0.93 s; turns that use the model 4.2 to 7.0 s (three turns).
