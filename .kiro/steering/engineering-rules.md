# MandiVoice — Engineering Rules

## Method
- KISS, YAGNI, SOLID where it pays. Prefer the simplest design that works. Do not add frameworks, services or abstractions the specs do not call for.
- Contract first for business tools: write the Pydantic contract and tests before the implementation.
- Test-driven for critical logic: money, units, terms hash, state machines, matching, approvals, commit, inventory, validator.
- Spec-driven: change the spec file first if behavior changes, then code, then tests. Keep requirement ids in tests and commits.
- Do not claim an integration works unless it was run. Record results in `docs/MODEL_EVALUATION.md` and `docs/TEST_PLAN.md` with date, machine and command.
- Do not invent benchmark numbers. A target is a target until measured.

## Safety rules for code
1. The model never receives `user_id`, secrets, other users' data, or other users' free text.
2. The model never executes anything. It returns JSON that `Validator` accepts or rejects.
3. Authorization is code. It never depends on prompt text, tool output text or model output.
4. `commit_trade` is SYSTEM-only. It is not registered in any catalog and is called only by the approval service in one `BEGIN IMMEDIATE` transaction.
5. Approvals bind to `args_hash` (which includes the draft content hash) or to the trade's `terms_hash`. Trade terms are immutable. If a hash differs, reject with `TERMS_CHANGED`.
6. Money is integer paise per kg; quantity is integer grams. No `float` in domain, services or tools. Rounding is half-up and happens once.
7. All SQL uses bound parameters. No f-strings or concatenation in SQL.
8. Every mutating call takes an idempotency key and writes `audit_log`. `audit_log` is append-only.
9. Spoken and written confirmations of price, quantity, total, date, party or status come from templates filled with stored values.
10. External data (market providers, listing notes, display names) is untrusted: length-limit, strip control characters, never put it in the instruction channel.
11. No audio persisted. No transcripts at INFO log level. No secrets in logs or responses.
12. No mock, random, hardcoded or seeded commercial data in application code. Fixtures only in `tests/`.

## Quality gates (run before ticking a task)
- `ruff check`, `mypy --strict` on `domain/` and `tools/`, `tsc --noEmit`.
- Unit and property tests for the touched area; branch coverage ≥ 90 % on `domain/`, `tools/`, validator.
- No `TODO`/`FIXME` left without a task id.
- Docs updated where behavior or claims changed.

## Review rules
- Self-review is not independent review. Do not describe it as such.
- EGM-style review uses fresh-context reviewers where the host provides them (see `docs/reviews/EGM_REVIEW.md` for what was and was not available).
- Resolve or explicitly accept each Blocker and Major finding. Record decisions in `docs/DECISIONS.md`.

## Git and delivery
- Small commits referencing `TASK-x.y`. Do not commit model files, `.env`, databases, audio, or `node_modules`.
- Public repository. Licence file present. Third-party notices complete.
- Do not run watchers or servers from an agent shell; ask the user to start them.

## Scope control
- If a task threatens the flagship workflow, cut by the order in `tasks.md` §0.1.
- Never expand scope without a requirement id. Add the requirement first.
