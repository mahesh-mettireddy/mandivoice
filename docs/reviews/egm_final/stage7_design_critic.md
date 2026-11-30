# Stage 7 Design Critic review: README.md

Reviewer: Design Critic Goldfish (read-only, no prior context).
Target: `README.md`, whole file.
Standard applied: `feature-spec-standard.md`, adapted to a README. The README is not a feature spec, so the Alternatives Rule is not applied. The "Risks & Limits" rule is applied to the "Known limits" section.
Method: static reading of `backend/app` and `frontend/src` against each README claim. Nothing was run: no application, Docker, servers or tests. Test counts and measured timings are therefore not independently confirmed.

## Part A. Claim-by-claim verdicts

| # | README claim | Verdict | Evidence |
|---|---|---|---|
| 1 | Model returns only `{goal, action}` from a list code has narrowed | Supported | `agent/planner.py:106` builds a JSON schema whose `action` enum is the allowed list (`additionalProperties: false`). `llm_choose` (line 111) rejects any output outside it. `agent/loop.py:38-45` builds the list, drops SYSTEM tools and offers user-only tools only to signed-in callers. |
| 2 | Model never sees user ids, secrets, other users' data or other users' free text | Supported | The prompt is the static system text, the few-shot examples, and `facts_line` (`planner.py:102`). That line holds the caller's own cleaned utterance, yes/no flags for crop, quantity and price, tool names already run, and the allowed list. Counterparty names, notes and ids are never passed. |
| 3 | Model never executes anything; code builds arguments and checks them | Supported | `agent/actions.py:BUILDERS` builds all arguments from this turn's mentions, stored slots or stored rows. Pydantic validation then runs in `tools/registry.py:run_tool`. `loop.py:_guard` can replace the model's choice but only with an action already in `allowed`. |
| 4 | Publishing, offers, counteroffers, trade preparation and cancellation each create an approval card; nothing happens until the signed-in user taps | Partly supported, one path contradicts it | Publish, offer, counter and prepare-trade: supported (`services/proposals.py:15,31-47`, `services/pending.py:48-95`, `api/deal_routes.py:161`). Approval needs a session and a CSRF token (`deal_routes.py:user_ctx`). Cancellation by voice or text is broken. See finding F1. |
| 5 | A trade commits only when both parties approve the same terms hash, in one database transaction that also updates stock and writes the receipt | Supported | `trades.py:approve_trade` (110-130) checks the hash, inserts the approval, counts approvals for that hash and calls `commit_trade` at `n >= 2`. `commit_trade` (133+) re-checks that the approvers are exactly the seller and the buyer. It then runs a guarded stock decrement, an inventory ledger row, the status flip, receipt numbering and the receipt insert. `deal_routes.py:196` wraps this in `dbm.tx`, which is `BEGIN IMMEDIATE` (`db.py:40`). Stock exhaustion cancels the trade instead of committing (`trades.py`, `cur.rowcount != 1` branch). |
| 6 | Trade terms never change after creation | Supported by code, not by the database | No statement updates `terms_json` or `terms_hash`. `prepare_trade` writes them once (`trades.py:78-108`). Unlike `audit_log`, there is no trigger or constraint enforcing this (`migrations/0001_init.sql:24-29` vs `60-61`). See F8. |
| 7 | Money is integer paise per kg, quantity is integer grams, no floating point | Mostly supported | `domain/units.py` uses `Decimal` with `ROUND_HALF_UP` once (lines 35, 46, 53, 57). Floats remain in two non-money places. See F7. |
| 8 | Every spoken or written confirmation of price, quantity, total or party is filled from a template using stored values | Supported | `agent/composer.py` and `services/announce.py` only call `i18n.render` (`i18n.py:render`) with values from stored rows. The LLM output is never used as reply text, only for choosing the action. `en`, `hi` and `te` catalogs each have the same 64 template ids. Caveat in F6 about what the browser speech fallback reads aloud. |
| 9 | Market data, listing notes and display names are untrusted input | Supported | Provider rows: `domain/market.py:_txt` (23) removes non-printable characters and caps length at 80. The response size is capped (`providers/market.py:9,43`). Names and notes pass through `clean_text` (`domain/units.py`, NFKC, control and bidi stripping, length cap). The React UI escapes them. None of them enters the planner prompt. |
| 10 | No audio is stored | Supported for audio, but transcripts are stored | Audio stays in memory (`voice/asr.py:127`) or goes to the worker over stdin (`asr.py:257`, `asr_worker.py`). No file write. The typed or transcribed text of every turn is saved (`agent/loop.py:171`). See F5. |
| 11 | No mock data | Supported on the code paths read | No hardcoded prices, users or offers. Planner few-shot examples are routing examples, not commercial data. `scripts/` was not audited. |
| 12 | Twelve languages targeted, none verified, English/Hindi/Telugu experimental, nine unavailable, status shown next to each name | Supported, with a gap | `resources/language_status.json` matches the README table exactly. `frontend/src/components/StatusStrip.tsx:19-22` shows the status in the picker. The gap is in F4. |
| 13 | Prices fall back to cache, then snapshot, then "unavailable"; source, date and freshness shown; "current" only if dated today in IST | Supported | `services/market.py:get_prices` tries live, then stored rows, which include the snapshot imported at start-up. `DATA_UNAVAILABLE` is raised when nothing is found. `domain/market.py:freshness` (45) returns "today" only for an equal date. `recommend` uses only rows from the last 3 days, otherwise "price_few". |
| 14 | Visitors can ask prices by voice, rate-limited | Supported | `api/app.py:217-226` limits by IP and cookie. Visitors get 15 s and 400 KB audio caps and only the price tools. |
| 15 | Contact sharing bound to the exact number shown | Supported | `trades.py:_consent` (66-76) compares the hash of the number shown to the hash of the current number and raises `CONTACT_CHANGED` on mismatch. The number is stored per approval and copied into the receipt snapshot only if consent was given. |
| 16 | 112 backend tests, 13 browser tests | Stale versus its cited source | `docs/TEST_PLAN.md:269` records the final pass as 114 backend and 17 browser tests. See F3. |

## Part B. Findings

### F1. Major. Cancelling a pending trade through the agent fails, contradicting the README

Scope: README "Safety design", second bullet ("...trade preparation and cancellation each create an approval card").

Evidence:
- `backend/app/agent/actions.py:208` lets `cancel_pending_trade` through the state guard whenever the user has a PENDING trade.
- `backend/app/agent/actions.py:217-234`: for gated tools `execute` calls `proposals.propose`.
- `backend/app/services/proposals.py:15` (`GATED_PROPOSABLE`) does not contain `cancel_pending_trade`. `propose` raises `FORBIDDEN "not a proposable action"` (line 41).
- `_ref` (proposals.py:17-47) has no branch for the tool. The `elif tool == "cancel_pending_trade"` branch in `approval_card` (line 87) is unreachable.
- `agent/loop.py:139` turns the error into the generic "error" reply.
- The only test mentioning the action (`backend/tests/test_audit_fixes.py:128`) checks that unclear words do not trigger it. No test covers a genuine "cancel the trade".

Effect: A judge who says "cancel the trade" while a trade is pending gets a generic error and no card. The cancel button in Deals (`InboxCards.tsx`, `/api/trades/{id}/cancel`) works, but it is a direct tap with no approval card.

Fix: Either (a) add `cancel_pending_trade` to `GATED_PROPOSABLE`, add a `_ref` branch returning `("trade", trade_id, terms_hash)` and a `pending.REF_HASH` entry, and add a test that the voice path produces a card and the tap cancels; or (b) remove the action from `STATE_CONDITIONS` so the model cannot choose it, and change the README to say cancellation is a button tap in Deals.

### F2. Major. On a Docker VM under 6 GB the Hindi and Telugu voices are never downloaded, so the README's voice claims do not hold on the minimum stated hardware

Scope: README "Run it" (3.6 GB download, "three Indic voices"), "What works" ("Spoken replies in English, Hindi, Telugu"), "Known limits" (Memory).

Evidence:
- `backend/app/config.py:20-22`: with `TTS_PRELOAD=auto` and a VM under 6 GB, only `en` is preloaded.
- `backend/app/models/manager.py:135-143` (`needed_ids`) adds TTS models only for the preloaded languages. `api/app.py:83` downloads only `needed_ids()`. Nothing else calls `ensure` (grep over `backend/app`).
- `api/app.py:198-199`: a voice that is not preloaded and has no files reports state "missing". The status strip then shows the voice as missing.
- The README requires only 4 GB for Docker and says the dev machine had 3.8 GB, so the stated minimum configuration is the affected one.
- The README's Known limits bullet says the app "loads only the English voice at start". It does not say that the other voices are not downloaded.
- Hindi and Telugu replies then fall back to the browser's speech synthesis (`frontend/src/audio.ts:88-96`). Quality depends on voices installed in the judge's browser.

Fix: Download every voice file in `needed_ids` regardless of `TTS_PRELOAD` (keep lazy loading into memory), or state plainly in the README that on a VM under 6 GB only the English neural voice is installed and Hindi and Telugu use browser speech. Also re-check the "about 3.6 GB" figure for that case.

### F3. Major. Test counts in the README disagree with the test plan it cites

Scope: README "What works", last row ("112 backend tests and 13 single-worker browser tests"), and the instruction to read `docs/TEST_PLAN.md`.

Evidence: `docs/TEST_PLAN.md:269` is the latest row: backend 114 passed, 17 browser tests. Line 264 and 268 give 13 for earlier runs. "112" does not appear in `TEST_PLAN.md`. It appears only in `docs/FINAL_QA_AUDIT.md:13`, where the auditor says it did not rerun the suites. `docs/FINAL_QA_AUDIT.md:20` also says the deck still carries older counts. Product rule 5 requires README claims to match recorded evidence.

Fix: Update the row to the latest recorded run (114 and 17) or, if the 17-test run is not accepted because the old voice test timed out once in a full run (line 269), say so in the README and quote the exact command and date. Do not cite a number the cited document does not contain. I could not count tests statically: `test_` definitions are parametrized, so the real count needs a run.

### F4. Major. "Unavailable" languages are selectable and processed, which the README does not say

Scope: README "Languages" table, nine rows "unavailable: Targeted only".

Evidence:
- `api/app.py:258` (`transcribe`) and `api/app.py:289-297` (`agent_turn`) accept any code in `i18n.languages()`, which lists all twelve.
- `frontend/src/components/StatusStrip.tsx:19-22` offers all twelve in the picker and does not disable the nine.
- `voice/asr.py:36-40` `script_ok` returns true for a language with no script range, so a Tamil recording is transcribed by the small Whisper model and passed on.
- `agent/intent.py` has patterns only for English, Hindi and Telugu, so most Tamil input will classify as "other" and get a help reply in English (`i18n.py:tpl` falls back to English).

Effect: A judge who picks Tamil, speaks, and sees a transcript and an English reply will read "targeted only" as inaccurate. The status label "Not available" is shown, but the app still tries.

Fix: Either reject recording and turns for `unavailable` languages with a clear localized message, or change the README row to "selectable but not supported; speech is transcribed by an unevaluated model and replies are in English".

### F5. Major. Transcripts and typed requests of signed-in users are stored without limit, and the README's privacy line does not say so

Scope: README "Safety design", "No audio is stored."

Evidence: `agent/loop.py:171` writes every user turn into `messages`. `api/app.py:_purge_visitors` (about 103-110) deletes only expired visitor conversations. Signed-in conversations have no expiry (`agent/state.py:load_conversation`, `exp = None` for users). `tool_executions` also stores arguments. The code is consistent with the engineering rule (no transcripts at INFO log, none found in logs), but the README gives a reader the impression that nothing about speech is retained.

Fix: Add one sentence: audio is never stored, the text of your requests is saved with your account, and visitor chats are deleted after 24 hours. Optionally add an account-level delete.

### F6. Major. User-facing behaviour a judge will hit that the README leaves out

Scope: README "Run it", "Try it alone", "Known limits".

Evidence and fix for each item (add a short "Things to know" list):
1. Host allow-list. `api/app.py:149-151` returns HTTP 400 "host not allowed" for any host other than localhost, 127.0.0.1, ::1, a private IP literal, `host.docker.internal`, `app`, or the host in `PUBLIC_BASE_URL`. A judge using a tunnel or public DNS name will see a bare JSON error. Say: set `PUBLIC_BASE_URL` in `.env` when opening the app by any other name.
2. Visitor limits. `config.py:64-72`: six voice and six text turns per minute per address and per browser, 15 s and 400 KB audio. Signed-in users: 20 turns and 30 voice requests per minute, 30 s audio. Several judges behind one address share the visitor limit.
3. Sign-in is required for any sell, buy or negotiate request; visitors get a sign-in message (`loop.py`, `need_signin`). Registration needs a typed handle (3 to 30 characters, a-z 0-9 _ -) and a password of 8 to 128 characters (`services/auth.py`, `domain/units.py:normalize_handle`). Five failed sign-ins lock that handle and address for 15 minutes (`auth.py:21,55`). Sessions last 12 hours idle, 7 days absolute.
4. Price warning gate. Publishing a listing priced below half or above twice the reference median needs an extra tick box (`ApprovalCard.tsx`, `listings.py:publish_listing`, `domain/market.py:112-117`).
5. Defaults chosen by code. `agent/actions.py:99` picks the top-ranked seller for an offer. `services/offers.py:77,81` defaults the quantity to the whole stock and the price to the midpoint of the market reference and the ask when the user gave none. The approval card shows the numbers, so this is safe, but a judge who says "make an offer" will see terms they did not speak. Likewise "accept the offer" picks the newest open offer to that user (`actions.py:136`, `offers.py:latest_open_to`).
6. Expiry: pending approvals 60 minutes, offers 48 hours, trades 24 hours, listings and needs 7 days (`config.py`, `listings.py`).
7. Hindi and Telugu approval screens contain English-only text in places: warnings in `ApprovalCard.tsx:46-48,55-57`, the "Reload" and "terms changed" messages in `InboxCards.tsx`, and canonical English crop names in the card rows. The README says labels are local-language.
8. Browser speech fallback. When no neural voice is available the browser reads the on-screen text, not the number-word speech text (`frontend/src/audio.ts:88-96`). The template guarantee still holds, but the reading depends on the browser's voices and number handling.
9. `GEMINI_API_KEY` appears in `docker-compose.yml:21`, `.env.example` and `config.py:61`, but nothing in `backend/app` uses it. A reader will wonder whether a cloud model is involved. Remove it or state it is unused.

### F7. Nit. "No floating point" is not literally true in `domain/`

Evidence: `domain/matching.py:21-29` uses float division and `round()` for match score points. `domain/market.py:116` compares a price with `reference_median / 2` using float division. Neither produces a stored or displayed money value, and the price-band check can differ from exact half only at an odd paise value.

Fix: Say "no floating point in stored or displayed money" in the README, or switch the band test to `price * 2 < reference` and `price > reference * 2`, and the score to integer arithmetic.

### F8. Nit. "Trade terms never change" is a code convention, not a database rule

Evidence: `migrations/0001_init.sql:60-61` adds append-only triggers for `audit_log` only. `trades.terms_json`, `trades.terms_hash` and `receipts` have none.

Fix: Add `BEFORE UPDATE` triggers that abort changes to `terms_json` and `terms_hash`, or reword the README to "the code never updates them".

### F9. Nit. The planner results line mixes two runs and uses a phrase list that overlaps the prompt's style

Scope: README "What works", row 2 ("29 to 30 right actions, 32 to 33 right goals").

Evidence: `docs/TEST_PLAN.md:263` records Docker 29/35 actions and 32/35 goals, and an earlier native run of 30/35 and 33/35. The README ranges match. The 35 phrases are written by the project team, and `scripts/eval_planner.py:1` says they are held out from the few-shot list (`planner.py:SHOTS`, 28 examples). I did not verify the separation independently.

Fix: Say "29 to 30 of 35 team-written phrases" and note the set is small and in-house, so "held-out" is not read as an independent benchmark.

### F10. Nit. The first-start timing is stated in two ways

Scope: README "Run it" (progress bar, "Price questions work as soon as the language model is ready") and "Known limits" (about two minutes to read the prompt).

Evidence: `docs/TEST_PLAN.md:261` records about 4.5 minutes from restart to everything ready with models already downloaded, and `docs/DEMO_SCRIPT.md:4` says several minutes on a 4 GB VM. `docs/FINAL_QA_AUDIT.md` notes the same mismatch for the script. The README's "about two minutes" covers only the language model prompt read.

Fix: Add "about 4.5 minutes to fully ready on the dev machine with models already downloaded, longer on the first download".

## Part C. Summary of risks and limits section

The "Known limits" section is candid and specific. It states the memory constraint, the CPU latency, the weak Hindi and Telugu speech results and the earlier 65/100 audit. It omits the three items that matter most for a reviewer: the cancellation path (F1), the voices that are not downloaded on small VMs (F2), and the host allow-list (F6 item 1).

## Count by severity

- Blocker: 0
- Major: 6 (F1, F2, F3, F4, F5, F6)
- Nit: 4 (F7, F8, F9, F10)
