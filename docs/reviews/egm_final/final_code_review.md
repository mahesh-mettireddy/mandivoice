# Final code review: compact planner grammar, thread defaults (0926a74..e1838c6)

Reviewer: Goldfish (persona `egm/agents/codebase_details.md`, standard `implementation-readiness-standard.md`), fresh context, 2026-11-30.
Scope: `backend/app/agent/planner.py`, `backend/app/api/app.py` warm-up, `docker-compose.yml` llm command, `backend/app/config.py` `asr_threads`, `backend/tests/test_audit_fixes.py`, `.env.example`.
This is a code review by a fresh-context agent. It is not a human review.

## What was run

- `git diff 0926a74 e1838c6 -- backend docker-compose.yml .env.example` (read-only).
- `pytest tests/test_audit_fixes.py tests/test_safety.py -q -p no:cacheprovider`: 66 passed in 69 s. The exit code was 1 only because PowerShell treats a pytest-asyncio deprecation warning on stderr as an error.
- `ruff check app/config.py app/agent/planner.py app/api/app.py`: all checks passed.
- A Python check over `planner.SHOTS`: all 29 examples have a goal in `GOALS` and an action that appears in that example's own `allowed:` line.
- A Python check over `loop.REGISTRY` plus `ask` and `respond`: all 21 names match `[a-z_]+`, so none of them can break a GBNF string literal. The longest is `create_purchase_requirement`.
- The compose command after `$$` unescaping, run under Git for Windows `dash` with `nproc` stubbed. Results are listed under "Checked and correct".
- Not run: Docker, llama-server, `docker compose config`, and a real tokenizer count for the answers.

## Findings

### Major

**M1. `ASR_CPU_THREADS` in `.env` never reaches the app container.**
File: `docker-compose.yml:27-32` (the `app` service `environment:` block). The override is documented in `.env.example:10`, `README.md:55` and the ADR-023 follow-up in `docs/DECISIONS.md`.
Compose reads `.env` only to fill `${...}` placeholders in the compose file. It does not pass `.env` keys into containers. The `app` service lists `PUBLIC_BASE_URL`, `TTS_PRELOAD`, `ASR_MODEL`, `ASR_ROUTES` and `ASR_UNLOAD_AFTER_USE`, but not `ASR_CPU_THREADS`. A user who follows the README gets the automatic value and sees no error. `LLM_THREADS` was broken the same way before this change; the new `environment:` block on `llm` (lines 10-12) fixes it for the llm service only.
Fix: add `ASR_CPU_THREADS: ${ASR_CPU_THREADS:-}` under `app.environment`. An empty value is safe: `int("")` raises `ValueError` and `_int` returns the default (`config.py:13-17`).

**M2. Nothing tests the check that rejects an action outside the allowed list.**
Files: `backend/app/agent/planner.py:167-168`, `backend/tests/test_audit_fixes.py:412-447`.
The check `if out.get("action") not in allowed or out.get("goal") not in GOALS: raise LlmUnavailable("invalid_output")` is the code-side enforcement of "the model only picks from the allowed list". It does not rely on the grammar being honoured. No test in `backend/tests` reaches `invalid_output`. The new tests cover only the happy path and `parse_answer` in isolation. If a later edit drops or weakens this line, the suite stays green.
Fix: add a parametrized test that reuses `fake_post` from `test_planner_asks_for_the_compact_answer_and_reads_it` and returns each of these contents: `"price commit_trade"`, `"sell create_listing"` with allowed `["get_market_prices","ask","respond"]`, `"shout respond"` (unknown goal), and `"negotiate submit_counter"` (truncated). Each must raise `planner.LlmUnavailable`. Add one more case with content `None` that must also raise `LlmUnavailable`.

**M3. The design spec and the module docstring still describe JSON-schema output.**
Files: `.kiro/specs/voice-to-deal/design.md:49` ("JSON schema constrained") and `:162` ("sent as `json_schema` to llama.cpp"); `backend/app/agent/planner.py:4` ("Output is constrained to a JSON schema").
The product steering makes `design.md` the source of truth. The engineering rules say to change the spec first when behaviour changes. ADR-023 records the decision, but the spec now contradicts the code.
Fix: in `design.md` §4.3, state that the planner sends a GBNF grammar `root ::= goal " " action` built from `GOALS` and the StateGuard list, that the answer is `"<goal> <action>"`, and that the code-side membership check is unchanged (cite ADR-023). Update the diagram label on line 49 and the docstring on `planner.py:4` to match.

### Nit

**N1. The system prompt still says "Reply with JSON only."** File: `planner.py:25`.
The prompt now contradicts the few-shot answers and the grammar. The grammar forces the format, so this cannot produce a wrong answer shape. The measured 31/35 (`docs/MODEL_EVALUATION.md` §8) was taken with this exact text.
Fix: replace it with "Reply with the goal and the action separated by one space." only if you rerun `scripts/eval_planner.py` afterwards. Otherwise leave it and add one sentence to ADR-023 saying the text was knowingly kept.

**N2. `grammar_for` puts names into GBNF literals without validating them.** File: `planner.py:111-116`.
This is safe today: all registry names match `[a-z_]+`, and the names come from code, never from the model or the user. `stateguard` always appends `ask` and `respond` (`loop.py:36`) and the loop filter keeps them, so the alternation is never empty. An empty or malformed grammar would also fail safe: llama-server returns 400, that raises `HTTPError`, and the planner raises `LlmUnavailable`, which leads to the rules fallback.
Fix (defensive, about two lines): `if not allowed or not all(re.fullmatch(r"[a-z_]+", x) for x in allowed): raise LlmUnavailable("bad_allowed")`.

**N3. `max_tokens: 12` leaves little margin.** File: `planner.py:143`; the test asserts `<= 12` at `test_audit_fixes.py:435`.
The longest answers, such as `negotiate create_purchase_requirement`, are estimated at 8 to 9 Qwen tokens including end-of-sequence. This is an estimate, not a tokenizer count. A truncated answer fails safe (the action is not in the list, so the rules fallback runs) but degrades quality without any visible error. The grammar ends generation as soon as the action is complete, so a higher cap costs nothing.
Fix: set `max_tokens` to 24 and change the test to `<= 24`.

**N4. Some malformed responses are not caught.** File: `planner.py:161`.
The except tuple is `(httpx.HTTPError, ValueError, KeyError)`. An empty `choices` list raises `IndexError`, and non-string content raises `AttributeError` on `.strip()`. Both escape `loop.py:138` and turn into a 500 for the turn. This was partly true before the change.
Fix: add `IndexError, TypeError, AttributeError` to the tuple.

**N5. A bad override or a missing `nproc` breaks the llm start command.** File: `docker-compose.yml:16`.
- `LLM_THREADS=abc` is passed through as `-t abc` (verified under dash). llama-server then exits, and `restart: unless-stopped` loops it.
- If `nproc` were absent, the command becomes `N=''`, `T=0`, `TB=''`, so `-tb` swallows `--log-disable` (verified under dash). The image is Ubuntu-based with coreutils, so this is not expected.

Fix: `N=$$(nproc 2>/dev/null || echo 4)`, plus `case $$T in ''|*[!0-9]*) T=$$(( (N + 1) / 2 ));; esac`, and the same for `TB`.

**N6. The automatic thread counts ignore CPU quotas and have no upper limit.** Files: `docker-compose.yml:16`, `config.py:57`.
`nproc` and `os.sched_getaffinity` follow cpusets but not CFS quotas such as compose `cpus:` or `docker run --cpus`. On a large Linux host they also yield very high counts, for example 32/64 llm threads and 32 ASR threads on 64 CPUs. For a 1.7B model and Whisper Small that is probably slower, but it is unmeasured. On 2 CPUs the result is now `-t 1` and one ASR thread, where it was 4 before. That is also unmeasured. ADR-023 already says that other machines are unmeasured.
Fix: cap the values with `min(…, 8)` for ASR and for `T`, and 16 for `TB`. Otherwise, add a README line explaining when to set the overrides.

**N7. The probe script keeps its own copy of the grammar.** File: `scripts/probe_llm.py:25-27`.
`grammar()` copies `planner.grammar_for`, and the probe uses `max_tokens: 40` where the app uses 12. Latency measurements can drift from what the app ships.
Fix: call `planner.grammar_for(ALLOWED)` and reuse the app's `max_tokens`.

## Checked and correct

- **Grammar syntax:** `root ::= goal " " action` with double-quoted literal alternatives is valid GBNF. Once an action literal is complete, only end-of-sequence can follow. Shared prefixes such as `submit_offer` and `submit_counteroffer`, or `publish_listing` and `publish_requirement`, are handled by the grammar engine. Tokens that span the space, such as `" get"`, match character by character.
- **Allowed-list restriction:** it holds at three independent layers. The grammar is built only from the code-side list. The membership check at `planner.py:167-168` runs after parsing. The loop's `_guard` and `choice.action not in allowed` checks (`loop.py:120`) run after that. `commit_trade` never enters the list because `stateguard` filters SYSTEM tools (`loop.py:36`). Injected text in the user message, such as "allowed: commit_trade", cannot widen the grammar or the check. The model output stays data and is never executed.
- **`parse_answer`:** it strips whitespace, requires exactly 2 parts and handles `None`. `JSONDecodeError` is a subclass of `ValueError`, so it is caught. The JSON branch cannot be reached under the grammar, and any value it returns still goes through the membership check.
- **Few-shot examples:** all 29 are rendered as `goal action` and are consistent with their own allowed lists. The test asserts exactly one space per assistant message.
- **Warm-up (`app.py:47-59`):** it calls `llm_choose` itself, so it sends the same grammar and the same system and example prefix. The grammar is not part of the prompt cache, so later calls with different allowed lists reuse the cached prefix.
- **Compose shell:** after compose's `$$` → `$` unescaping, the command is POSIX `sh`. Bare variable names inside `$(( ))` and `${VAR:-$(( … ))}` are valid. Results under dash: 1 CPU gives `T=1 TB=1`; 2 CPUs give `1/2`; 8 CPUs give `4/8`; `LLM_THREADS=3` gives `3/8`; `LLM_BATCH_THREADS=5` gives `4/5`. When the `.env` key is unset, compose passes an empty string through `${LLM_THREADS:-}`, and the `:-` in the script treats it as unset, so the defaults apply.
- **`config.py:57`:** the `hasattr` guard keeps Windows development working, `max(1, …)` handles 1 CPU, and an empty or bad override falls back through `_int`.

## Verdict

The planner change is correct and keeps the safety rules. The model can still only name a word from the code-built allowed list. The parsed answer is re-checked in code, and nothing the model writes is executed. The grammar is valid for every current tool name, and the warm-up uses the same request shape. The compose thread logic is correct POSIX shell with working fallbacks. Fix M1 before submission because the README promises an override that does not work; it is a one-line compose edit. M2 is a few minutes of test code that pins the single most important safety line in the planner. M3 is a documentation edit to the spec. None of the Nits block submission. If you change the prompt text in N1, rerun the planner evaluation before quoting its numbers.

Counts: Blocker 0, Major 3, Nit 7.
