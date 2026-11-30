# MandiVoice — Voice-to-Deal: Technical Design

**Status:** v1.3 (v1.1 Goldfish fixes, the owner's ten corrections, and the final-review fixes; `docs/reviews/EGM_REVIEW.md`). Authoritative together with `requirements.md` and `tasks.md`.
**Rule:** Where `docs/*.md` repeats anything here, this file wins.
**Evidence rule:** Facts marked **[V]** were verified on 2026-11-29 against the cited source (see `docs/MODEL_EVALUATION.md` §2). Facts marked **[A]** are assumptions to be settled by a spike in §17. Nothing here has been run as an integrated system.

---

## 1. Context and constraints

- Deadline: 2026-11-30 23:59 IST (confirmed by organizer emails). About 29 hours remained at the time of the first draft. The design prefers one boring path per concern. **The voice-first agent is the primary product and is built first as a vertical slice** (visitor voice price discovery); the REST cards remain an accessibility and fallback path, not a substitute for it.
- Frozen: a modular monolith (`app`) plus a llama.cpp sidecar (`llm`); SQLite; LangGraph; React/TypeScript/Vite/Tailwind; FastAPI; faster-whisper; Indic Tiny TTS; Qwen3-1.7B Q4_K_M.
- The LLM is small (1.7 B). The design makes it do as little as possible: **extract intent and slots and propose the next action as schema-constrained JSON**. Everything that must be correct (numbers, authorization, state transitions, money, confirmations) is deterministic code.

### 1.1 Key design decisions (full ADRs in `docs/DECISIONS.md`)

| # | Decision | Why |
|---|---|---|
| D1 | Agent-proposed gated actions are database `pending_actions` bound to an `args_hash` that includes the content hash of the referenced draft, decided by an authenticated tap. LangGraph `interrupt()` is not used. | Durable, auditable, restart-safe, immune to draft changes after the card is shown. |
| D2 | `commit_trade` is a SYSTEM function called only by the approval service in one `BEGIN IMMEDIATE` transaction. | The model can never reach it. Exactly-once is a database property. |
| D3 | Every statement containing a number, party or status is rendered from a localized template filled with stored values. LLM prose is P2 and off. | A 1.7 B model cannot be trusted to speak numbers in Telugu or Hindi. Round-trip test R-TRD-09 becomes possible. |
| D4 | Money = integer paise per kg; quantity = integer grams. | No floating point; exact quintal conversion. |
| D5 | Two SQLite files: `app.db` (business) and `checkpoints.db` (LangGraph). If TASK-S-06 selects the plain loop, `checkpoints.db` disappears. | Separate lock domains. Business facts never live in checkpoints. |
| D6 | The `app` container downloads and verifies all models, including the GGUF, onto a shared volume. `llm` starts when the file appears. | One downloader with retries, checksums and progress for the readiness UI. |
| D7 | REST with polling. No SSE or WebSocket in P0. | Fewer moving parts. |
| D8 | The planner returns intent, slots and one next action; a deterministic `StateGuard` lists legal actions per workflow state. | A small model picks reliably from a short list. |
| D9 | **Trade terms are immutable.** To change terms, the pending trade is cancelled (`TERMS_CHANGED`) and negotiation continues on a new offer. | Removes version bookkeeping and the approval-reset race. |
| D10 | No free text (names, variety, notes, market strings) is ever placed in the model context; ModelViews expose only ids, enums, numbers, dates and charset-validated canonical names. | Closes the injection channel structurally. |

---

## 2. System architecture

```mermaid
flowchart LR
  subgraph Browser["Browser"]
    UI["React SPA<br/>mic, transcript, cards, approvals"]
  end
  subgraph App["Container 1: app (Python 3.11)"]
    API["FastAPI routers<br/>auth, market, voice, agent, approvals, tools"]
    VOICE["Voice<br/>faster-whisper small INT8<br/>Indic Tiny TTS, P0 for the validated language"]
    AGENT["Agent runtime<br/>planner, validator, evaluator, composer"]
    TOOLS["Tool registry<br/>typed contracts"]
    DOM["Domain services<br/>market, listings, offers, trades, approvals"]
    MM["Model manager<br/>download, verify, readiness"]
    DB[("SQLite app.db<br/>checkpoints.db<br/>WAL")]
  end
  subgraph LLM["Container 2: llm"]
    LS["llama.cpp server<br/>Qwen3-1.7B Q4_K_M<br/>GBNF grammar constrained"]
  end
  subgraph Ext["Network"]
    DH["api.dharun.dev<br/>Agmarknet mirror, keyless"]
    HF["huggingface.co<br/>pinned model files"]
    DG["api.data.gov.in<br/>P2, key optional"]
    GM["Gemini API<br/>P2, off by default"]
  end
  UI -->|"REST same origin"| API
  API --> VOICE
  API --> AGENT
  AGENT --> TOOLS
  API --> TOOLS
  TOOLS --> DOM
  DOM --> DB
  AGENT -->|"HTTP on compose network"| LS
  DOM -->|"httpx"| DH
  DOM -.-> DG
  MM -->|"anonymous download"| HF
  AGENT -.-> GM
  MM -->|"shared volume"| LS
```

---

## 3. Repository layout and module boundaries

```
docker-compose.yml  .env.example  models.lock.json  Makefile (make check)
README.md  LICENSE  NOTICE  THIRD_PARTY_NOTICES.md
backend/
  pyproject.toml  uv.lock  Dockerfile
  app/
    main.py config.py
    api/ domain/ services/ tools/ agent/ voice/ models/ providers/ db/
    resources/   languages.yaml language_status.json geography.yaml lexicon/ i18n/
  tests/         fixtures live ONLY here
frontend/        Vite + React + TS + Tailwind
data/snapshots/  dated Agmarknet snapshot + manifest.json
scripts/         build_snapshot.py loc_count.py eval_language.py smoke.sh
docs/  .kiro/
```

Dependency rule (import-lint test): `api → services → domain`; `tools → services`; `agent → tools`; `domain` imports nothing from the others; providers are injected through interfaces defined in `services`. Nothing in `app/` imports from `tests/`. Run `uvicorn` with `--workers 1`.

---

## 4. Agent harness

### 4.1 Lifecycle

```mermaid
flowchart TD
  S(["Turn from a signed-in user or a visitor: text or transcript + language"]) --> I["ingest<br/>validate, own conversation or visitor cookie, rate limits, visitor mode = market tools only"]
  I --> C["assemble_context<br/>ModelViews of own drafts, pending actions, last 6 messages, this turn's results"]
  C --> N["number_extract<br/>deterministic digits and number words with roles"]
  N --> P["plan<br/>LLM call, JSON-schema constrained<br/>intent, slots, one next action"]
  P --> V{"validate<br/>allowlist, schema, ownership,<br/>units, role grounding, bounds, StateGuard"}
  V -->|"rejected: needs user input"| A["compose: ask one slot"]
  V -->|"rejected: invalid output, first time"| P
  V -->|"rejected: invalid twice"| A
  V -->|"read or draft tool"| X["execute tool via registry"]
  V -->|"gated tool"| G["create pending_action<br/>return approval card"]
  V -->|"respond"| R["compose reply"]
  X --> E["evaluate<br/>success, recoverable, needs input, fatal"]
  E -->|"success, more steps, tool calls lt 5"| C
  E -->|"recoverable, tool calls lt 5"| P
  E -->|"needs input"| A
  E -->|"done or limit reached"| R
  E -->|"fatal"| R
  G --> R
  A --> R
  R --> T["persist messages, trace, state"]
  T --> O(["Return replies, cards, trace id"])
```

Notes:
- The limit is 5 executed tool calls and 60 s wall clock per turn (R-AGT-01.2).
- The turn ends at every approval card and every question. Approval decisions arrive through REST.
- After 2 consecutive planning failures in a conversation the UI shows the matching form-style card (R-LANG-03.6).
- LangGraph supplies the node graph and `AsyncSqliteSaver`. Spike S-06 is time-boxed to 30 minutes; if it blocks, the same nodes run as a plain async loop behind `AgentRuntime` (ADR-003) and `checkpoints.db` is dropped.

### 4.2 Nodes

| Node | Input → Output | Deterministic? | Failure handling |
|---|---|---|---|
| `ingest` | request → `TurnState` (user, language, text, source) | yes | rate limit → `busy`; foreign conversation → 404 |
| `assemble_context` | `TurnState` → prompt parts (ModelViews only) | yes | none |
| `number_extract` | text, language → `NumberMention {value, unit?, role?, span}` where role ∈ quantity, price, other | yes (lexicon) | none found is valid |
| `plan` | prompt, schema → `PlanStep` | no (LLM) | invalid JSON → one retry with error text, then ask |
| `validate` | `PlanStep` → `Accepted(call)` or `Rejected(code)` | yes | recorded in trace |
| `execute` | `ToolCall` → `ToolResult` | yes | typed error |
| `evaluate` | `ToolResult` → class | yes | table in §7.4 |
| `compose` | state → replies + cards | yes (templates) | `error_generic` template |

### 4.3 Planner contract (conceptual; final schema fixed in TASK-2.2)

```jsonc
{
  "intent": "price_query | sell | buy | find_match | negotiate | accept | history | cancel | correction | other",
  "slots": {
    "commodity_text": "string | null",       // as spoken, in the user's script; resolved deterministically
    "quantity": { "value": "number", "unit": "kg | quintal | tonne | other" },
    "price":    { "value": "number", "per": "kg | quintal | tonne | unknown" },
    "location_text": "string | null",
    "ref": "string | null"                   // an id from a card the user pointed at
  },
  "action": { "type": "tool", "tool": "<allowed tool name>", "arguments": { } }
          | { "type": "ask",  "slot": "<slot name>" }
          | { "type": "respond" }
}
```

- The planner answer is constrained by a GBNF grammar built from the actions legal in the current state: `"<goal> <action>"`, `max_tokens` 12 (ADR-023, replacing the earlier `json_schema` request). Code, not the model, builds every tool argument and rejects any action outside the allowed list (`planner.llm_choose`, tested in `test_planner_rejects_an_action_outside_the_allowed_list`).
- Thinking is off (`--reasoning off` [V]), temperature 0, `cache_prompt: false`. Reproducibility is not assumed (llama.cpp documents that prompt caching can make results non-identical [V]).
- The model receives the caller's own sanitized utterance as untrusted quoted input (delimited data field, never merged into policy text); it never sees `user_id`, tokens, contact numbers, other users' data, or any counterparty/provider free text (D10).
- **Commodity and place are resolved by code** (lexicon + FTS5 + `geography.yaml`) from the transcript; `commodity_text` and `location_text` are hints only.
- **Numeric role grounding:** `slots.quantity.value` must equal a `NumberMention` with role quantity (adjacent to a mass unit); `slots.price.value` must equal a mention with role price (currency or "per" cue); otherwise `NUMBER_NOT_GROUNDED`. A price whose unit is `unknown` makes the agent ask for the unit.
- Context budget with `-c 6144 -np 2` (3072 tokens per slot; KV cache about 0.7 GB from 114,688 B/token for this model): schema + catalog ≤ 1500, messages ≤ 600, results ≤ 800 tokens; TASK-2.2 includes a test that counts tokens. S-01 may change `-c`/`-np`. The visitor slot is a nested limit: total 2 slots, at most 1 for visitors.

### 4.4 `StateGuard` (legal actions; the union of all rows that apply)

| Condition (from DB) | Legal actions |
|---|---|
| visitor (not signed in) | `get_market_prices`, `search_markets`, `ask`, `respond` only; ephemeral conversation; one LLM slot reserved for authenticated users |
| authenticated user (always) | `get_market_prices`, `search_markets`, `calculate_revenue`, `get_trade_history`, `generate_receipt`, `create_listing`, `create_purchase_requirement`, `search_sellers`, `search_buyers` (P1), `ask`, `respond` |
| own draft listing is complete | `publish_listing` |
| own draft requirement is complete | `publish_requirement` |
| match results (candidate ids) are in context | `rank_matches`, `draft_offer` |
| user has own draft offer | `submit_offer` |
| user is recipient of an `OPEN` offer | `submit_counteroffer`, `prepare_trade` |
| user is a party of a `PENDING` trade | `cancel_pending_trade` (the approval itself is a tap, not a tool) |
| user has a published posting | `close_posting` |

`commit_trade` is never legal for the model. The table is data in `agent/stateguard.py`, tested exhaustively (TC-AGT-04).

### 4.5 Policies

- **Clarification:** one missing required slot per question; text is a template (R-AGT-08).
- **Correction:** `intent=correction` updates the active draft; the service layer then supersedes any pending action referencing it (R-AGT-06.4).
- **Injection:** free text never enters model context (D10); a test renders the prompt and asserts the corpus strings are absent (TC-AGT-16).
- **Concurrency:** `asyncio.Semaphore(LLM_SLOTS)`; waiters time out at 20 s (R-AGT-11.3). `-np 2` is **[A]**.
- **Degradation:** if `llm` is not ready, `plan` is skipped and the composer returns `not_ready`; cards remain usable.

---

## 5. Transaction sequence

```mermaid
sequenceDiagram
  autonumber
  participant A as "User A (Telugu)"
  participant UA as "App: agent + services"
  participant DB as "SQLite app.db"
  participant MK as "Market providers"
  participant B as "User B (Hindi)"
  participant UB as "App: agent + services"

  A->>UA: voice: 500 kg tomatoes near Hyderabad, find price, help me sell
  UA->>UA: ASR te, plan, validate
  UA->>MK: get_market_prices(Tomato, Hyderabad)
  MK-->>UA: records with provenance
  UA->>DB: store observations, tool_executions
  UA-->>A: price card, asks asking price and unit (template)
  A->>UA: voice: 22 rupees per kg
  UA->>DB: create_listing draft
  UA->>DB: pending_action PUBLISH_LISTING (args_hash incl. draft hash)
  UA-->>A: approval card with exact terms
  A->>UA: tap Approve (args_hash, CSRF)
  UA->>DB: one tx: decision, publish_listing, audit

  B->>UB: voice: need 500 kg tomatoes near Hyderabad, find seller
  UB->>DB: search_sellers, rank_matches
  DB-->>UB: A's listing
  UB-->>B: match card (Hindi)
  B->>UB: voice: offer 20 rupees per kg
  UB->>DB: draft_offer, pending_action SUBMIT_OFFER
  B->>UB: tap Approve
  UB->>DB: offer v1 OPEN

  A->>UA: opens inbox
  UA-->>A: offer v1 from B
  A->>UA: voice: counter 21 rupees
  UA->>DB: pending_action SUBMIT_COUNTEROFFER
  A->>UA: tap Approve
  UA->>DB: offer v2 OPEN, v1 COUNTERED
  B->>UB: inbox shows v2; voice: accept
  UB->>DB: pending_action PREPARE_TRADE (offer, terms_hash H)
  B->>UB: tap Approve
  UB->>DB: tx: trade PENDING (terms, H), offer v2 ACCEPTED, approval(B, H)
  A->>UA: inbox shows trade; taps Approve (H)
  UA->>DB: BEGIN IMMEDIATE
  UA->>DB: insert approval(A, H); verify both approvals, status, expiry, listing, inventory
  UA->>DB: decrement inventory where available gte qty; ledger; trade COMMITTED; receipt; audit
  UA->>DB: COMMIT
  UA-->>A: confirmation rendered from committed record (Telugu)
  UB-->>B: confirmation rendered from committed record (Hindi)
```

If the user who prepared the trade (the offer's recipient) submits a counteroffer while the trade is pending, the trade is cancelled with `TERMS_CHANGED` in the same transaction and the sequence resumes at the offer step. If the other party taps Reject, the trade is cancelled with `REJECTED` and the offer returns to `OPEN`.

---

## 6. State machines

```mermaid
stateDiagram-v2
  direction LR
  state "pending_action" as PA {
    [*] --> PENDING
    PENDING --> EXECUTED: "tap Approve with matching args_hash; executed in the same transaction"
    PENDING --> FAILED: "precondition fails at execution"
    PENDING --> REJECTED: "tap Reject"
    PENDING --> EXPIRED: "60 min"
    PENDING --> SUPERSEDED: "referenced draft changed"
  }
```

```mermaid
stateDiagram-v2
  direction LR
  state "trade (terms immutable)" as TR {
    [*] --> PENDING: "prepare_trade approved by the recipient"
    PENDING --> COMMITTED: "both approvals match terms_hash; inventory ok"
    PENDING --> CANCELLED: "REJECTED, CANCELLED_BY_PARTY, TERMS_CHANGED, INVENTORY_UNAVAILABLE"
    PENDING --> EXPIRED: "24 h"
    COMMITTED --> [*]
    CANCELLED --> [*]
    EXPIRED --> [*]
  }
```

```mermaid
stateDiagram-v2
  direction LR
  state "offer" as OF {
    [*] --> DRAFT: "draft_offer, private"
    DRAFT --> OPEN: "submit_offer or submit_counteroffer approved"
    OPEN --> COUNTERED: "recipient counters"
    OPEN --> ACCEPTED: "prepare_trade approved"
    OPEN --> DECLINED: "recipient taps Decline"
    OPEN --> WITHDRAWN: "offerer taps Withdraw"
    OPEN --> EXPIRED: "48 h"
    ACCEPTED --> OPEN: "trade cancelled or expired, offer unexpired"
    ACCEPTED --> EXPIRED: "trade cancelled or expired, offer expired"
  }
```

Posting (listing or requirement): `DRAFT → PUBLISHED → (CLOSED | EXPIRED | SOLD_OUT)`; `SOLD_OUT` applies to listings only. A `DRAFT` is visible only to its owner. Expiry of postings, offers, pending actions and trades is evaluated as a query predicate with an injectable `Clock`; visitor conversation rows are the exception and are physically deleted by the purge job (R-AGT-01.3).

---

## 7. Tool contracts

### 7.1 Common rules

- Input models never contain `user_id`; the registry injects `ctx.user_id` from the session. Only `get_market_prices` and `search_markets` are callable without authentication (visitor mode); every other tool requires a signed-in user.
- Ids are UUID4 strings. Quantity fields are integer grams (`quantity_g`), money integer paise (`*_paise`, `price_paise_per_kg`). Tools accept user-facing `{value, unit}` at the boundary and convert once in `domain/units.py`.
- Each result includes `meta: {tool_version, executed_at, duration_ms}`.
- Classes: `READ`, `DRAFT`, `GATED`, `SYSTEM`.
- Idempotency: every mutating call takes an `idempotency_key`. REST callers send `Idempotency-Key`; the harness and approval service derive it from `pending_action_id`. The key row `(user_id, key, request_hash, response_json)` is written in the effect's transaction; same key with a different request hash returns `CONFLICT` (HTTP 409).
- Audit: every mutation and every approval decision, including rejections and denials, writes `audit_log` in the same transaction.
- Drafts carry a `draft_hash = sha256(canonical_json(fields))`. Gated pending actions store the `draft_hash`; execution recomputes it and returns `TERMS_CHANGED` on mismatch. Any change to a draft supersedes its pending actions.

### 7.2 Catalog (19 tools: the 17 named in the brief plus `publish_requirement` and `close_posting`)

| Tool | Class | Priority | Purpose |
|---|---|---|---|
| `get_market_prices` | READ | P0 | Normalized records, statistics, suggested ask |
| `search_markets` | READ | P0 | Resolve commodity / market / district names (thin wrapper over the resolvers) |
| `create_listing` | DRAFT | P0 | Create or update a draft listing |
| `publish_listing` | GATED | P0 | Publish a complete draft |
| `create_purchase_requirement` | DRAFT | P0 | Create or update a draft requirement |
| `publish_requirement` | GATED | P0 | Publish a complete draft requirement (addition) |
| `search_sellers` | READ | P0 | Published listings matching a need |
| `search_buyers` | READ | P1 | Published requirements matching a listing or query |
| `rank_matches` | READ | P0 | Deterministic score and reasons (thin wrapper over `domain/matching.py`) |
| `calculate_revenue` | READ | P0 | Exact quantity × price (thin wrapper over `domain/money.py`) |
| `draft_offer` | DRAFT | P0 | Private offer draft with suggested terms |
| `submit_offer` | GATED | P0 | Send offer v1 |
| `submit_counteroffer` | GATED | P0 | Send offer vN+1; cancels a pending trade on the parent |
| `prepare_trade` | GATED | P0 | Create trade PENDING and record the preparer's approval |
| `commit_trade` | SYSTEM | P0 | Atomic commit; approval service only |
| `cancel_pending_trade` | GATED | P0 | Cancel before commit |
| `generate_receipt` | READ | P0 | Return the stored immutable receipt (thin wrapper) |
| `get_trade_history` | READ | P0 | History scoped to the caller |
| `close_posting` | GATED | P0 | Close own listing or requirement (addition) |

Non-agent REST actions (no tool, tap only): approve/reject a trade, decline/withdraw an offer.

### 7.3 Contracts

`?` marks optional. Preconditions and validations are enforced in services.

**`get_market_prices`** — READ
- In: `commodity: str`, `state?`, `district?`, `market?`, `date?: YYYY-MM-DD (≤30 days back)`, `limit?: 1..200`.
- Out: `records[]` (commodity, variety, grade, state, district, market, obs_date, min/max/modal_paise_per_quintal, modal_paise_per_kg?), `stats {n_markets (distinct), min, median, max, geography_used, latest_obs_date, identical_prices: bool}`, `suggested_ask_paise_per_kg?`, `per_market[]`, `freshness`, `provenance {provider, source, licence, attribution, retrieved_at, source_version}`, `providers_tried[]`.
- Validation: commodity resolves (R-DATA-08) else `COMMODITY_AMBIGUOUS`/`COMMODITY_UNKNOWN`; place via R-DATA-09. Side effects: `market_fetches`, `market_observations`. Errors: `DATA_UNAVAILABLE`, `RATE_LIMITED`.

**`search_markets`** — READ — In: `query`, `kind: commodity|market|district|state`, `limit?`. Out: `matches[] {canonical_name, kind, score}`.

**`create_listing`** — DRAFT
- In: `listing_id?` (update), `commodity`, `variety?`, `quantity {value, unit}`, `ask_price?: {value, per}`, `state?`, `district?`, `available_until?`, `note?`.
- Out: `listing {id, status: DRAFT, fields…, draft_hash}`, `missing_fields[]`, `price_warning?`.
- Pre: if `listing_id`, owned and `DRAFT`. Validation: R-MKT-01. Location defaults to profile. Effects: insert/update draft; supersede pending actions; audit. Errors: `UNIT_UNSUPPORTED`, `QUANTITY_OUT_OF_RANGE`, `PRICE_OUT_OF_RANGE`, `INVALID_STATE`, `NOT_FOUND`.

**`publish_listing`** — GATED — In: `listing_id`, `draft_hash`. Pre: owned, `DRAFT`, complete incl. ask price; hash matches. Effects: `PUBLISHED`, `published_at`, `expires_at`. Errors: `PRECONDITION_FAILED`, `INVALID_STATE`, `TERMS_CHANGED`. Idempotent via pending action id.

**`create_purchase_requirement` / `publish_requirement`** — mirror the listing contracts with `quantity_required`, `max_price?`, `needed_by`.

**`search_sellers`** — READ — In: `commodity`, `state?`, `district?`, `min_quantity?`, `max_price?`, `limit?≤20`. Out: `candidates[] {listing_id, seller_handle, seller_display_name, district, state, commodity, variety, available_g, ask_price_paise_per_kg, published_at, expires_at}`. Excludes own, unpublished, expired, zero-stock. Empty list is a success. (The seller strings are for the UI card; the model sees only ids, numbers and enums.)

**`search_buyers`** (P1) — mirror over requirements.

**`rank_matches`** — READ — In: `need {commodity, quantity_g, max_price_paise_per_kg?, district?, state?}` or `supply {listing_id}`; `candidate_ids[]`; `sort_by?`. Out: `ranked[] {id, score 0..100, reasons[] {code, points}}`. Points: variety match 10; geography same district 30, same metro group 25, same state 15; quantity coverage `30 × min(1, available/needed)`; price compatibility 30 if ask ≤ max (or max unknown), else `30 × max(0, 1 − (ask−max)/max)`. Ties: `published_at` then `id`. Constants in `domain/matching.py`.

**`calculate_revenue`** — READ — In: `quantity`, `price`. Out: `total_paise`, `vs_reference?`. `total_paise = round_half_up(quantity_g × price_paise_per_kg / 1000)`; no fees.

**`draft_offer`** — DRAFT
- In: `listing_id`, `quantity?`, `price?`, `parent_offer_id?`. Out: draft offer (`status: DRAFT`) with `suggested_price_paise_per_kg` and `basis` per R-NEG-01.1.
- Pre: listing published and unexpired; quantity ≤ available; caller ≠ listing owner for buyer-side drafts. Errors: `INVENTORY_UNAVAILABLE`, `SELF_TRADE`, `INVALID_STATE`.

**`submit_offer`** — GATED — In: `offer_id` (draft), `draft_hash`. Out: offer `OPEN`, `expires_at`. Errors: `INVENTORY_UNAVAILABLE`, `EXPIRED`, `SELF_TRADE`, `ROUND_LIMIT`, `TERMS_CHANGED`.

**`submit_counteroffer`** — GATED
- In: `parent_offer_id`, `quantity?`, `price?`, `draft_hash`. Pre: caller is the parent's recipient; parent `OPEN`, or `ACCEPTED` with a `PENDING` trade; version < 10.
- Effects (one transaction): if the parent is `ACCEPTED`, cancel its pending trade (`TERMS_CHANGED`); set parent `COUNTERED`; insert the new `OPEN` offer.

**`prepare_trade`** — GATED
- In: `offer_id`, `terms_hash`. Pre: caller is the recipient of an `OPEN` offer; listing published, unexpired, inventory ≥ quantity now; no `PENDING` trade for the offer. Execution (one transaction): rebuild terms from the DB, compare `terms_hash` (else `TERMS_CHANGED`), insert trade `PENDING` (`expires_at` = +24 h), set offer `ACCEPTED`, insert the caller's approval for the hash, audit.
- Out: `trade {id, status, terms, terms_hash, approvals {seller, buyer}}`. Errors: `INVENTORY_UNAVAILABLE`, `INVALID_STATE`, `FORBIDDEN`, `SELF_TRADE`, `TERMS_CHANGED`.

**Trade approval (REST tap, not a tool):** `POST /api/trades/{id}/approve {terms_hash, share_contact}`; the preparer's `share_contact` choice travels in the `PREPARE_TRADE` decision body (`{decision, args_hash, share_contact}`) and is stored with their approval; it cannot be changed afterwards. The contact number is never placed in terms, `args_hash`, logs, trace or ModelViews. One `BEGIN IMMEDIATE` transaction: verify caller is the other party; verify status `PENDING`, unexpired, and `terms_hash`; insert approval (unique `(trade_id, user_id)`); if both approvals exist, run the commit steps below. `POST /api/trades/{id}/reject` cancels with `REJECTED`.

**`commit_trade`** — SYSTEM — inside the approval transaction:
1. `SELECT` the trade; require `PENDING`, unexpired, approvals of both parties whose `terms_hash` equals the trade's.
2. `UPDATE listings SET quantity_available_g = quantity_available_g - :q WHERE id=:id AND status='PUBLISHED' AND available_until >= :today AND quantity_available_g >= :q`; rowcount must be 1, else set the trade `CANCELLED(INVENTORY_UNAVAILABLE)` and commit that outcome.
3. Insert `inventory_ledger(delta_g = -q)`; set listing `SOLD_OUT` if available reaches 0.
4. `UPDATE trades SET status='COMMITTED', committed_at=:now WHERE id=:id AND status='PENDING'`; rowcount must be 1.
5. Insert `receipts` (unique per trade; number from `receipt_counter`; `seller_snapshot` and `buyer_snapshot` hold handle, display name, district, and the `shared_phone` stored on that party's approval **only if that approval has `share_contact=1`**; later profile edits have no effect), `audit_log`. Each snapshot is shown only to the other party, and only after commit (R-TRD-11).
Idempotency: a repeat finds `COMMITTED` and returns the stored result.

**`cancel_pending_trade`** — GATED — In: `trade_id`, `reason?`. Pre: caller is a party; trade `PENDING`. Effect: `CANCELLED(CANCELLED_BY_PARTY)`, offer returns to `OPEN` if unexpired.

**`generate_receipt`** — READ — In: `trade_id`. Out: stored receipt. Never creates.

**`get_trade_history`** — READ — In: `commodity?`, `counterparty_name?`, `from?`, `to?`, `status?`, `limit?≤50`. Scoped to `seller_id=me OR buyer_id=me`.

**`close_posting`** — GATED — In: `posting_id`, `kind`. Effect: `CLOSED`; open offers on it become `EXPIRED`; pending trades on it are cancelled `INVENTORY_UNAVAILABLE`.

### 7.4 Error taxonomy and evaluator classes

| Code | Class | Notes |
|---|---|---|
| `AUTH_REQUIRED`, `FORBIDDEN`, `SELF_TRADE` | fatal | template, no replan |
| `NOT_FOUND`, `INVALID_STATE`, `EXPIRED`, `ROUND_LIMIT`, `CONFLICT` | fatal for the turn | explain current state |
| `COMMODITY_AMBIGUOUS`, `COMMODITY_UNKNOWN`, `PLACE_AMBIGUOUS`, `UNIT_UNSUPPORTED`, `QUANTITY_OUT_OF_RANGE`, `PRICE_OUT_OF_RANGE`, `NUMBER_NOT_GROUNDED`, `PRICE_UNIT_MISSING`, `VALIDATION_FAILED`, `PRECONDITION_FAILED` | needs_user_input | ask one slot |
| `DATA_UNAVAILABLE` | recoverable once | retry with wider geography, then report |
| `INVENTORY_UNAVAILABLE`, `TERMS_CHANGED` | needs_user_input | show current terms; a trade cancelled by these reasons is final |
| `RATE_LIMITED`, `LLM_UNAVAILABLE` | fatal | `busy` / `not_ready` template |
| `INTERNAL` | fatal | generic template, correlation id |

---

## 8. Data model

```mermaid
erDiagram
  USERS ||--o{ SESSIONS : has
  USERS ||--o{ LISTINGS : "sells via"
  USERS ||--o{ REQUIREMENTS : "buys via"
  USERS ||--o{ CONVERSATIONS : owns
  LISTINGS ||--o{ OFFERS : "receives"
  OFFERS ||--o| OFFERS : "parent of"
  OFFERS ||--o{ TRADES : "accepted into"
  LISTINGS ||--o{ TRADES : "supplies"
  TRADES ||--o{ TRADE_APPROVALS : "collects"
  TRADES ||--o| RECEIPTS : "produces"
  LISTINGS ||--o{ INVENTORY_LEDGER : "tracks"
  TRADES ||--o{ INVENTORY_LEDGER : "causes"
  USERS ||--o{ PENDING_ACTIONS : "must decide"
  CONVERSATIONS ||--o{ MESSAGES : contains
  CONVERSATIONS ||--o{ TOOL_EXECUTIONS : logs
  USERS ||--o{ AUDIT_LOG : "acts in"
  MARKET_FETCHES ||--o{ MARKET_OBSERVATIONS : yields

  USERS { text id PK  text handle UK  text display_name  text password_hash  text preferred_lang  text state  text district  text contact_phone  text created_at }
  SESSIONS { text token_hash PK  text user_id FK  text csrf_token  text created_at  text last_seen_at  text expires_at }
  LISTINGS { text id PK  text seller_id FK  text commodity  text variety  int quantity_total_g  int quantity_available_g  int ask_price_paise_per_kg  text state  text district  text status  text note  text available_until  text created_at  text published_at }
  REQUIREMENTS { text id PK  text buyer_id FK  text commodity  text variety  int quantity_required_g  int max_price_paise_per_kg  text state  text district  text status  text needed_by  text created_at  text published_at }
  OFFERS { text id PK  text listing_id FK  text from_user_id FK  text to_user_id FK  int quantity_g  int price_paise_per_kg  text status  text parent_offer_id FK  int version  text expires_at  text created_at }
  TRADES { text id PK  text listing_id FK  text offer_id FK  text seller_id FK  text buyer_id FK  text terms_json  text terms_hash  text status  text cancel_reason  text created_at  text expires_at  text committed_at }
  TRADE_APPROVALS { text id PK  text trade_id FK  text user_id FK  text terms_hash  int share_contact  text shared_phone "the exact number shown on the card, null unless consented"  text decided_at }
  RECEIPTS { text id PK  text trade_id FK UK  int receipt_no UK  text terms_json  text terms_hash  text seller_snapshot  text buyer_snapshot  text created_at }
  INVENTORY_LEDGER { text id PK  text listing_id FK  text trade_id FK  int delta_g  text created_at }
  PENDING_ACTIONS { text id PK  text user_id FK  text kind  text tool_name  text args_json  text args_hash  text status  text expires_at  text turn_id  text result_json  text decided_at  text created_at }
  CONVERSATIONS { text id PK  text user_id FK "null for visitors"  text visitor_id "random cookie id, visitors only"  text language  text created_at  text expires_at "visitors: +24 h" }
  MESSAGES { text id PK  text conversation_id FK  text role  text text  text lang  text template_id  text params_json  text created_at }
  TOOL_EXECUTIONS { text id PK  text conversation_id FK  text turn_id  text tool  text args_json  text authz_decision  text status  text error_code  int duration_ms  text created_at }
  AUDIT_LOG { int id PK  text ts  text actor_user_id  text action  text entity_type  text entity_id  text details_json }
  IDEMPOTENCY_KEYS { text user_id PK  text key PK  text request_hash  text response_json  text created_at }
  MARKET_FETCHES { text id PK  text provider  text query_json  int http_status  text status  text retrieved_at  int record_count }
  MARKET_OBSERVATIONS { text id PK  text fetch_id FK  text origin  text commodity  text variety  text grade  text state  text district  text market  text obs_date  int min_paise_per_quintal  int max_paise_per_quintal  int modal_paise_per_quintal  text source_version  text retrieved_at }
```

Auxiliary tables not drawn: `receipt_counter(id, next_no)`, `turn_metrics(turn_id, asr_ms, llm_ms, tools_ms, created_at)`, FTS5 virtual tables `commodity_fts`, `place_fts`. `market_observations.origin` is `live` or `snapshot`.

Constraints (SQL, not only code):
- `listings.quantity_available_g BETWEEN 0 AND quantity_total_g`.
- `trade_approvals` unique `(trade_id, user_id)`; `receipts.trade_id` unique; at most one `PENDING` trade per offer via a partial unique index on `trades(offer_id) WHERE status='PENDING'`.
- `CHECK (seller_id <> buyer_id)` on trades; `CHECK (from_user_id <> to_user_id)` on offers.
- `audit_log` triggers: `BEFORE UPDATE` and `BEFORE DELETE` → `RAISE(ABORT, 'append-only')`.
- Pragmas per connection: `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`, `synchronous=FULL`.
- Invariant (property test): `quantity_total_g + SUM(ledger.delta_g) = quantity_available_g`.
- `market_observations` unique `(origin, commodity, variety, grade, market, obs_date)`. Values come only from provider responses or the snapshot builder.
- Timestamps: `YYYY-MM-DDTHH:MM:SS.sssZ` fixed width, so lexical order is chronological.

---

## 9. Voice, language and message rendering

### 9.1 Voice pipeline
```
MediaRecorder (webm/opus, mp4/aac, or wav) → POST /api/voice/transcribe
 → decode (PyAV bundled with faster-whisper [A: S-02]) → 16 kHz mono
 → faster-whisper small, int8, language=<UI language>, initial_prompt=<domain words>, vad_filter=true
 → script check → transcript → shown to the user, editable → POST /api/agent/turn
```
- `AsrProvider.transcribe(audio, lang) -> {text, language, avg_logprob, duration}`. Low `avg_logprob` marks numbers "please confirm" (R-VOICE-02.6).
- Script check: ≥ 60 % of letters in the expected Unicode block(s). On failure the text stays visible, editable, and text input is offered (no repeat loop). Rationale: Whisper script failures are reported in the literature — large-v3 script collapse on Malayalam (arXiv 2604.08786) and on Telugu (arXiv 2605.03073, from the search snippet); smaller Whisper models emitting Latin text for Indic languages is described as a pattern in 2604.08786 per the review. None of these is a result for Small on our domain phrases **[A: S-02]**.
- Third-party model-card figures suggest zero-shot Whisper Small is weak on Telugu and Hindi read speech (a review found a LoRA-adapted Small card reporting WER near 100 % for Telugu FLEURS); these are not stock `faster-whisper-small` INT8 numbers and not our domain. Plan accordingly: **S-02 runs first among the model spikes**; if Telugu fails, Telugu input is text/dictation-first and its status stays `experimental`.
- Whisper language tokens for all 12 target codes: the Hub tags of `Systran/faster-whisper-small` list `en hi te ta kn ml mr bn gu pa as ur` **[V]**. A tag is not accuracy.
- Browsers: Chrome records `audio/webm;codecs=opus`, Safari `audio/mp4`; the client picks via `MediaRecorder.isTypeSupported`. Microphone needs HTTPS or localhost [V: MDN]. Voice is validated on desktop Chrome at localhost; mobile voice is claimed only after a phone test over HTTPS (R-VOICE-01.4).

### 9.2 Speech output (P0 for the validated language; P1 for others)
- `TtsProvider.synthesize(speech_text, lang, voice) -> wav`.
- Indic Tiny TTS ONNX per language [V: repos for hi, ta, bn, te, ml, gu, pa, kn, mr, as, or, en; CC-BY-4.0; ONNX needs only ONNX Runtime + NumPy; repo names use the language word, e.g. `indic-tiny-tts-telugu`, not `-te`]. No Urdu model [V]; eSpeak NG lists `ur` [V] (P2).
- Telugu card facts [V]: Telugu script only (Latin skipped); whole numbers spoken in-language; decimals, percentages, currency symbols not converted and skipped. hi/en behavior **[A]**. The 7× real-time figure was measured by the author with PyTorch on a 4 vCPU Xeon thread; our path is ONNX and is unmeasured.
- `speechtext.render(template_id, params, lang)`: removes `₹`, `%`, Latin letters; writes decimals and paise as words; writes units as words; keeps integers as digits only if S-04 shows they are read correctly. Party names are not spoken (handle omitted or spelled), so they cannot alter numeric round-trip checks.
- The `indic_tiny_tts` module name collides across language snapshots **[A]**; S-04 decides between one pinned code snapshot with per-language model folders and a vendored copy (MIT code, attribution kept).
- Neural TTS is built first for the candidate validated language (English, then Hindi, then Telugu; R-LANG-04), preloaded at startup. For languages without a working neural voice the UI may use browser `speechSynthesis` when a voice exists, otherwise text only; such languages cannot be `verified`.

### 9.3 Languages and resources
- `languages.yaml` entries: `code, name_native, name_en, script_blocks, whisper_code, tts {kind: indic_tiny|espeak|none, repo, revision, voices[]}, numerals {lexicon_id}, ui_catalog_id`.
- `language_status.json`: all `unavailable` until a smoke test passes (→ `experimental`) and an evaluation passes R-LANG-02 (→ `verified`).
- **Number lexicon (P0 en/hi/te)**: digits (ASCII, Devanagari, Telugu numerals), number words to 99, hundred/thousand/lakh, Hindi "डेढ़ / ढाई / साढ़े" forms, Telugu forms with unit suffixes (కిలో/కిలోలు, క్వింటాల్/క్వింటాళ్లు), roles from adjacent unit or currency/"per" cues. A table of ≥ 50 cases per language is written before the extractor (TASK-2.3).
- **Commodity lexicon** (`lexicon/commodities.yaml`, ~40 common items en/hi/te) and **geography** (`geography.yaml`: states, districts, aliases in en/hi/te for Telangana and Andhra Pradesh first, then the largest producing states; metro groups, e.g. Hyderabad + Ranga Reddy + Medchal Malkajgiri). These are language resources and need fluent-speaker review (R-LANG-02.6). FTS5 + fuzzy matching resolves transliterations.
- `experimental` behavior: workflow runs; localized notice; numbers marked "please confirm" (R-LANG-03.5).

### 9.4 Messages and templates
- `resources/i18n/<lang>.yaml` maps `template_id → string with {named} placeholders`, filled only from stored values or tool results.
- Template IDs (P0): `price_summary, price_single_value, no_market_data, ask_commodity, ask_quantity, ask_price, ask_price_unit, ask_location, ask_confirm_number, draft_ready, approval_needed, published, no_sellers_publish_requirement, only_own_postings, match_summary, offer_draft, offer_sent, offer_received, counter_received, trade_prepared, waiting_other_party, trade_committed, trade_cancelled, terms_changed, inventory_unavailable, history_summary, history_empty, not_ready, busy, unauthorized, script_mismatch, experimental_notice, error_generic, price_warning, no_reference`.
- Composer rule: template choice is a pure function of `(last tool result code, workflow state)`; the LLM cannot choose templates or alter placeholders. LLM prose is P2 and off.
- This catalog is UI localization, not simulated agent behavior (R-ZMD-03.4).

---

## 10. Market data design

```
MarketService.get_prices(query) →
  [official provider, P2, if key] → DharunProvider → ObservationCache (live) → ObservationCache (snapshot) → Unavailable
```
- `DharunProvider`: `GET https://api.dharun.dev/v1/mandi?commodity=&state=&district=&market=&date=&limit=` → `{data:[{date,state,district,market,commodity,variety,grade,min_price,max_price,modal_price}], meta:{total, source{name,url,licence,version,retrieved,attribution}, note}}`; rupees per quintal; last 30 days; `RateLimit-*` headers; 600 units/min/address; `Cache-Control: max-age=1800` [V: observed 2026-11-29]. Telangana tomato returned 11 rows, 3 in Hyderabad district. Unknown commodity or old date returns HTTP 200 with empty `data` and an explanatory note [V].
- `GET /v1/mandi/commodities?state=` lists commodity names as Agmarknet spells them (e.g. `Bhindi(Ladies Finger)`) [V] and seeds FTS and the place list.
- The official API (`api.data.gov.in/resource/9ef84268-…?api-key=`) returned HTTP 400 "Authorization field missing" without a key [V]. It is P2 and never needed by the default workflow.
- Responses are size-capped, schema-validated per record; invalid records dropped. Provider strings are charset/length checked before storage.
- Normalization in `domain/market.py`; `paise_per_kg = paise_per_quintal / 100` with `Decimal`, round half up once.
- Freshness: `today` if `obs_date == today(IST)`; `recent` if within 3 calendar days inclusive; else `historical`.
- Recommendation (R-DATA-07): distinct markets, geography ladder district → metro group → state → national, ≥ 3 markets, ≤ 3 days. All rows used are shown.
- **Observed data caveat [V]:** on 2026-11-29 the three Hyderabad "Rythu Bazar" tomato rows reported identical min, max and modal 1800 ₹/quintal; Rythu Bazars are farmers' markets, so the card says "reported market price" and, when all contributing rows are identical, states that markets report one identical price (R-DATA-07.4). I did not verify whether those prices are administered.
- Hyderabad sits exactly at the ≥ 3-market threshold in that sample; the metro-group rung exists so that one missing report does not drop the recommendation straight to state level.
- Snapshot: `scripts/build_snapshot.py` iterates commodities × states within the rate limit and writes `data/snapshots/agmarknet-<start>_<end>.jsonl.gz` plus `manifest.json` (retrieval time, provider, source_version, licence, rows, SHA-256), imported at first start into `market_observations` with `origin='snapshot'`. Rebuild on submission day; the provider keeps only 30 days.

---

## 11. Security design (summary; detail in `docs/SRD.md`)

- **Authentication:** Argon2id; sessions as random 256-bit tokens (SHA-256 stored), rotated at login; cookie `HttpOnly; SameSite=Lax; Path=/` (`Secure` over HTTPS); CSRF token in `X-CSRF-Token`; `Origin` check on all unsafe methods including login/register; `Host` allowlist; throttling by `(handle, IP)` with a dummy verify for unknown handles.
- **Authorization:** one `AuthContext(user_id)` per request; services take `ctx`; repositories require owner parameters; foreign rows return the same 404; `conversation_id` ownership verified.
- **Approval binding:** `args_hash = sha256(canonical_json({tool, args incl. draft_hash, user_id, pending_action_id, expires_at}))`. The decision runs in one transaction: `UPDATE pending_actions SET status='EXECUTING' … WHERE status='PENDING' AND expires_at > :now` then the effect, then `EXECUTED` with `result_json`; a repeat returns `result_json`.
- **Terms hash:** `sha256(canonical_json(terms))`, canonical = UTF-8, sorted keys, no whitespace, integers only, ids as strings, excluding the trade id.
- **Concurrency:** all writes use `BEGIN IMMEDIATE`; commit uses conditional `UPDATE … WHERE available >= :q`; approvals use unique constraints; idempotency keys in the effect transaction.
- **Prompt injection:** D10 and §4.5; ModelViews; the `Validator` is the sole authority.
- **Rate limits (in-process, single worker):** login, registration (per IP), signed-in voice (30/min/user), agent turns (20/min/user). **Visitors** (R-SEC-03.2): per IP and per anonymous cookie, 6 voice uploads/min and 60/h, 6 agent turns/min and 60/h, 6 speech syntheses/min, 15 s audio, tools limited to the two market tools, one LLM slot; cookie-only limits are bypassable by dropping the cookie, so the IP limit is the hard one. Behind a TLS tunnel all clients may share one IP; trust `X-Forwarded-For` only from a configured proxy.
- **Transport/headers:** same origin; no CORS; `X-Content-Type-Options`, `Referrer-Policy: no-referrer`, restrictive CSP.
- **Privacy:** no email, Aadhaar, bank or exact address; audio deleted after transcription; logs contain ids only. **Contact numbers** appear only in `trade_approvals.shared_phone` and the receipt snapshot; never in `audit_log` (it records that sharing occurred), logs, trace, ModelViews, `idempotency_keys`, `pending_actions.result_json`, `messages`, or the TTS cache (speech of receipts omits the number); receipt responses are per-viewer with `Cache-Control: no-store`.
- **Visitor mode:** random cookie `mv_visitor` (`HttpOnly; SameSite=Lax`, no personal data); conversations carry `visitor_id` and `expires_at`; a purge job runs at startup and hourly and deletes visitor `conversations`, `messages`, `tool_executions` older than 24 h; visitor market GET, voice, speech and agent limits per R-SEC-03.2; ASR/TTS single-job semaphores with bounded queues; size and duration checked before decode; limiter memory LRU-bounded; tool arguments canonicalized before use.
- **Voice is not authentication.** Approvals by tap only.

---

## 12. API surface

| Method and path | Auth | Purpose |
|---|---|---|
| `GET /api/health` | none | liveness |
| `GET /api/readiness` | none | component states and progress |
| `POST /api/models/{id}/retry` | none, rate-limited | retry failed download |
| `POST /api/auth/register`, `/login`, `/logout`; `GET /api/auth/me` | none/U | accounts, CSRF token |
| `GET /api/market/prices`, `/api/market/search` | none | market intelligence (visitors allowed) |
| `POST /api/voice/transcribe` | none (visitor limits) or U | audio → transcript |
| `POST /api/messages/{id}/speech` | owner (visitor cookie or user) | agent message → wav |
| `POST /api/agent/turn` | none (visitor mode) or U | run one agent turn; visitors limited to the market tools |
| `PATCH /api/me` | U | profile incl. optional `contact_phone` |
| `GET /api/conversations/{id}/messages` | owner | restore transcript and cards |
| `GET /api/inbox` | U | offers, trades awaiting me, cancellations |
| `POST /api/approvals/{id}/decision` | U | approve/reject pending action: `{decision, args_hash, acknowledge_price_warning?, share_contact?, shown_phone_hash?}` (`CONTACT_CHANGED` if the hash is stale) + `Idempotency-Key` |
| `GET/POST/PATCH /api/listings`, `/api/requirements` | U | tool-parity (drafts, search) |
| `POST /api/offers`, `POST /api/offers/{id}/counter`, `/decline`, `/withdraw` | U | tool-parity; submit/counter create pending actions; decline/withdraw are taps |
| `POST /api/trades` (prepare, creates pending action; decision body adds `share_contact`), `POST /api/trades/{id}/approve` (body `{terms_hash, share_contact, shown_phone_hash?}`; `CONTACT_CHANGED` if the profile number changed since the card was shown), `/reject`, `/cancel`, `GET /api/trades` | U | trade flow |
| `GET /api/receipts/{id}`, `GET /api/history` | U (party) | receipt, history |
| `GET /api/credits` | none | attributions and licences |
| `GET /api/languages` | none | language registry with status badges (reads `language_status.json`) |
| `GET /api/turns/{id}/trace` | owner or visitor cookie | execution trace for a reply |

Request/response bodies are the Pydantic models of §7.3, exported as OpenAPI; TASK-1.12 generates and commits `openapi.json`.

---

## 13. Frontend design

- Stack: React 19, Vite 8, Tailwind 4, TypeScript pinned to a 5.x line (not 7.x under deadline) **[A: TASK-0.2; fallback is JavaScript-compatible `tsc` 5.x]**. State: `useReducer` + context; `fetch` wrapper adds CSRF and `Idempotency-Key`. Bundled Noto fonts for Latin, Devanagari, Telugu.
- Four tabs: **Talk** (default), **Market** (works without login), **Deals** (drafts, published postings, inbox, negotiation timeline, "evaluate alone" help card), **History**. A status strip (reachable on every screen) shows language selector with status badge, model readiness dots, data freshness, trace toggle.
- **Talk:** large mic (≥ 72 px), press-and-hold or toggle; states `idle / listening / processing / speaking / awaiting approval`; "still working" cue at 5 s; transcript list with inline cards; text box (typing, OS dictation, dictation-tool); per-reply speaker and trace.
- **Approval card:** exact terms in digits and words, counterparty handle + display name, price warning with second confirm control, for trades an unticked "share my phone number with the other party after commit" control (only if a number is stored), read-aloud, large Approve/Reject. The Talk screen works signed out for market questions. Disabled while `args_hash` is stale; refreshes on `TERMS_CHANGED`.
- **Negotiation workspace:** timeline of offers; actions counter (steppers), accept (→ trade card), decline, withdraw.
- **Receipt:** printable page; disclaimer per R-TRD-10.
- **Accessibility:** base 18 px, 48 px targets, `aria-live="polite"`, focus management, no color-only states, reduced motion, language attribute, own speech starts only on request when a screen reader is detected.
- **No dead controls.** **UI i18n:** en, hi, te catalogs in P0; others fall back to English and say so.
- **Solo evaluation:** login remembers the last handle; second login in a profile replaces the first session; README documents normal + private windows.

---

## 14. Deployment

```mermaid
flowchart TB
  subgraph Host["Host with Docker Compose"]
    subgraph net["compose network"]
      APP["app<br/>python 3.11 slim + built SPA<br/>port 8000"]
      LLM["llm<br/>llama.cpp server pinned by digest<br/>port 8080 internal only"]
    end
    V1[("volume mandi-data<br/>app.db, checkpoints.db, caches")]
    V2[("volume models<br/>GGUF, whisper, tts, state.json")]
    APP --- V1
    APP -->|"read write"| V2
    LLM -->|"read only"| V2
  end
  USER["User browser"] -->|"http localhost:8000"| APP
  APP -->|"http://llm:8080"| LLM
  APP -.->|"HTTPS"| HF["huggingface.co"]
  APP -.->|"HTTPS"| API["api.dharun.dev"]
```

### 14.1 Compose (illustrative, validated in S-05)
```yaml
services:
  app:
    build: ./backend            # multi-stage: Node build of ./frontend, then python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
    ports: ["8000:8000"]        # follow the organizer template if it differs
    volumes: ["mandi-data:/data", "models:/models"]
    environment: { LLM_BASE_URL: "http://llm:8080" }
    restart: unless-stopped
    healthcheck: { test: ["CMD", "python", "-c", "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health')"], interval: 10s, timeout: 3s, retries: 5, start_period: 20s }
  llm:
    image: ghcr.io/ggml-org/llama.cpp:server-v1.1.0@sha256:ce3817b50dae557848c3a5b7df6264f25b08792c9fc39d35b4e67e1d19b15b20
    restart: unless-stopped
    entrypoint: ["/bin/sh", "-c"]
    command:
      - >
        until [ -f /models/llm/Qwen3-1.7B-Q4_K_M.gguf.ok ]; do sleep 2; done;
        exec /app/llama-server --host 0.0.0.0 --port 8080
        -m /models/llm/Qwen3-1.7B-Q4_K_M.gguf --jinja --reasoning off -c 6144 -np 2
    volumes: ["models:/models:ro"]
    healthcheck: { test: ["CMD-SHELL", "<chosen in S-05: curl, or bash /dev/tcp, whichever the image has>"], interval: 10s, retries: 60, start_period: 30s }
volumes: { mandi-data: {}, models: {} }
```
**[V]** Tag `server-v1.1.0` exists on GHCR and resolves to index digest `sha256:ce3817b5…b15b20` with amd64, arm64 and s390x manifests (re-checked 2026-11-29; a reviewer's claim that no `server-v*` tag exists was contradicted by the registry response). **[A]**, settled in S-05: the image has `/bin/sh` and `/app/llama-server`; which health-check tool is present (dash does not support `/dev/tcp`, so `bash` or `curl` must exist); the `.ok` handshake; Windows Docker Desktop (WSL2) memory cap; arm64. If the wrapper fails, fall back to `llama-server -hf …` inside `llm` with no progress bar.

### 14.2 Model manager
- State per model in `/models/state.json`: `not_started → downloading(progress) → verifying → loading → ready | failed(reason)`.
- Downloads: `huggingface_hub` `hf_hub_download(repo, filename, revision=<sha>)` anonymous [V: pinned-revision URLs answered HTTP 200 without a token for every file checked]. SHA-256 compared with `models.lock.json`; 3 retries with 2/8/30 s backoff; then `failed` plus manual retry. The `.ok` marker is written only after the hash matches and contains the hash.
- Order: LLM → ASR small → TTS of the validated candidate language (`TTS_PRELOAD`, default `en`; P0). Other TTS languages on demand. Startup never blocks on any model; the mic is enabled once ASR is ready and a deterministic price-query path works without the LLM (R-VOICE-02.8).
- `models.lock.json` is produced by a script from the Hub API (TASK-2.1). Verified values, full: Qwen3 Q4_K_M sha256 `d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5` (1,282,439,264 B, revision `daeb8e2d528a760970442092f6bf1e55c3b659eb`); faster-whisper-small `model.bin` sha256 `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671` (483,546,902 B, revision `536b0662742c02347bc0e980a01041f333bce120`); Telugu TTS ONNX hashes in `docs/MODEL_EVALUATION.md` §2.1.

### 14.3 Configuration (all optional)
`DATA_GOV_IN_API_KEY`, `GEMINI_API_KEY`, `LLM_BASE_URL`, `LLM_SLOTS`, `TRUSTED_PROXIES` (default none), `VISITOR_LIMITS_*` (all visitor limits, raisable for tests and demos), `ASR_MODEL` (`small|base`), `ASR_CPU_THREADS`, `TTS_PRELOAD`, `MANDIVOICE_KEEP_AUDIO`, `LOG_LEVEL`, `PUBLIC_BASE_URL`. Defaults make the product work with none set.

---

## 15. Observability

- JSON logs with `request_id`, `user_id`, `turn_id`, `tool`, `status`, `duration_ms`. No transcripts at INFO.
- `GET /api/readiness` doubles as the status page.
- `turn_metrics` holds per-turn ASR, LLM and tool timings for `TC-NFR-*`.

---

## 16. Test strategy (details in `docs/TEST_PLAN.md`)

- Pure domain logic first, test-driven: money/units, terms hash, state machines, matching, recommendation, inventory.
- Service tests on a temporary real SQLite file; one threaded concurrency test plus a property test.
- Agent tests: planner replaced by recorded outputs **only inside tests** to exercise validator, StateGuard, loop bounds, approvals; a separate real-model `eval` run records results and also asserts the rendered prompt excludes the injection corpus (a stub would pass vacuously).
- HTTP provider tests use a local test server; one `live` test hits the real API.
- Playwright E2E with two isolated browser contexts; audio through Chromium fake-capture flags from human-recorded WAV files under `tests/audio/`.
- Static checks via `make check`: ruff, mypy, tsc, import-lint, SQL-string scan, forbidden-import scan, licence inventory. No hosted CI is assumed.

---

## 17. Spikes and open assumptions

| ID | Question | Pass criterion | Fallback |
|---|---|---|---|
| S-02 (first) | faster-whisper small INT8 on en/hi/te domain phrases, browser webm/mp4 decode, script check, prompt bias | per language: quantity, unit and commodity right in ≥ 7 of 10 short phrases | Telugu text-first and `experimental`; larger Whisper (not size-verified here) if RAM allows |
| S-01 | Qwen3-1.7B Q4_K_M plans valid JSON with the schema; latency and RSS; `-np 2`; context budget | ≥ 9 of 10 valid per language (insufficient to claim quality; sufficient for schema go/no-go) | flat schema; Qwen3-4B (license/size to verify); form-first path |
| S-05 | Compose boots; handshake; health check tool; port; Docker Desktop memory cap | `app` healthy while `llm` waits; `llm` serves after marker | `-hf` inside `llm` |
| S-03 | Provider fetch, normalization, cache, snapshot builder within rate limit | snapshot for target commodities × states built; contract test passes | smaller snapshot |
| S-06 | LangGraph `AsyncSqliteSaver` loop (30 min box) | one turn persists and resumes | plain loop |
| S-07 | Browser microphone on desktop Chrome at localhost (phones only if time) | blob accepted by ASR | text/dictation only |
| S-04 (P0, English first) | Indic Tiny TTS ONNX load, module collision, numbers, eSpeak Urdu (P2) | audible, correct numbers for 5 sentences in the candidate language | next candidate language; if none works, R-LANG-04.4 applies (report, do not claim voice-first) |

Unverified until spiked: model quality in Telugu and Hindi, ASR accuracy on rural speech, RAM and latency on a 4-core CPU, first-run time, arm64, `anyOf` grammar conversion, TTS number handling outside Telugu.

---

## 18. Traceability (requirement → design → tasks → tests)

| Requirement | Design § | Tasks | Test cases |
|---|---|---|---|
| R-PLAT-01 | 14.1 | 0.1, 0.2, S-05, 1.13, 5.2, 5.6 | TC-PLAT-01, TC-PLAT-02 |
| R-PLAT-02 | 2, 14 | S-05 | TC-PLAT-02, TC-PLAT-09 |
| R-PLAT-03 | 14.2 | 2.1, 4.1 | TC-PLAT-03, TC-UI-06 |
| R-PLAT-04 | 14.2 | 2.1 | TC-PLAT-04, TC-PLAT-05 |
| R-PLAT-05 | 8, 14 | 1.1, 2.5 | TC-PLAT-06, TC-E2E-04, TC-AGT-11 |
| R-PLAT-06 | 14.1 | S-05, 2.1 | TC-PLAT-07, TC-PLAT-08 |
| R-PLAT-07 | 14 | 5.4 | TC-NFR-03, TC-NFR-04 |
| R-DATA-01..05 | 10 | S-03, 1.4 | TC-DATA-01..05, TC-DATA-09 |
| R-DATA-06 | 10 | 5.5 | TC-DATA-06 |
| R-DATA-07 | 10 | 1.4 | TC-DATA-07 |
| R-DATA-08 | 9.3, 10 | 1.4, 2.3 | TC-DATA-08, TC-LANG-03 |
| R-DATA-09 | 9.3 | 1.4, 2.3 | TC-DATA-10 |
| R-ZMD-01..03 | 1, 9.4 | 1.1, 1.6, 2.5, 4.9, 5.1 | TC-ZMD-01..05 |
| R-AUTH-01..02 | 11 | 1.3 | TC-AUTH-01..03, TC-AUTH-07, TC-AUTH-09, TC-AUTH-10 |
| R-AUTH-03..05 | 11 | 1.3, 1.12, 2.5 | TC-AUTH-04..06, TC-AUTH-08, TC-AUTH-09, TC-AUTH-11 |
| R-AGT-01.3, R-SEC-03.2 | 4.4, 11 | 1.3, 2.4, 2.5 | TC-AUTH-11, TC-SEC-11 |
| R-LANG-04 | 9.2, 9.3, 17 | S-02, S-01, S-04, 3.2, 5.3 | TC-LANG-07 |
| R-TRD-11 | 7.3, 8, 13 | 1.3, 1.9, 4.6, 4.8 | TC-TRD-19, TC-TRD-20 |
| R-VOICE-01 | 9.1, 13 | S-07, 3.3 | TC-VOICE-01, TC-VOICE-02, TC-VOICE-08 |
| R-VOICE-02 | 9.1 | S-02, 3.1 | TC-VOICE-02..04 |
| R-VOICE-03, 04 | 13 | 3.3, 4.3 | TC-UI-01, TC-VOICE-02, TC-VOICE-09 |
| R-VOICE-05 | 9.2 | S-04, 2.6, 3.2 | TC-VOICE-06, TC-VOICE-07 |
| R-VOICE-06 | 9.1 | 3.1 | TC-VOICE-05 |
| R-LANG-01, 02 | 9.3 | 2.3, 5.3, 5.8 | TC-LANG-01, TC-LANG-04, TC-LANG-05 |
| R-LANG-03 | 9.3 | 2.3, 4.11 | TC-LANG-02, TC-LANG-06 |
| R-AGT-01, 04 | 4 | 2.4, 2.5 | TC-AGT-03, TC-AGT-04 |
| R-AGT-02 | 4.3 | S-01, 2.2 | TC-AGT-01, TC-AGT-02 |
| R-AGT-03 | 4.2, 4.3 | 2.2 | TC-AGT-14, TC-AGT-16 |
| R-AGT-05 | 4.2, 11 | 2.4 | TC-AGT-05, TC-AGT-15, TC-SEC-01 |
| R-AGT-06 | 4.1, 7.1, 11 | 1.8, 2.5 | TC-AGT-06..08, TC-TRD-16, TC-TRD-18 |
| R-AGT-07 | 7.4 | 2.5 | TC-AGT-09 |
| R-AGT-08 | 4.5 | 2.5 | TC-AGT-08, TC-AGT-14 |
| R-AGT-09 | 9.4 | 2.6 | TC-AGT-13, TC-TRD-12 |
| R-AGT-10 | 15 | 1.11, 4.9 | TC-AGT-10, TC-UI-05, TC-ZMD-05 |
| R-AGT-11 | 4.5 | 2.5 | TC-AGT-11, TC-AGT-12, TC-PLAT-07 |
| R-AGT-12 | 11 | 2.2, 2.4 | TC-SEC-01 |
| R-TOOL-01..05 | 7 | 1.12 | TC-TOOL-01..07 |
| R-MKT-01..05 | 7.3, 8 | 1.2, 1.5, 1.6 | TC-MKT-01..09 |
| R-NEG-01, 02 | 7.3, 13 | 1.7, 4.6 | TC-NEG-01..06 |
| R-TRD-01..06 | 5, 6, 7.3 | 1.8, 1.9, 1.10 | TC-TRD-01..09, TC-TRD-13..18 |
| R-TRD-07, 08 | 7.3 | 1.9, 4.8 | TC-TRD-10, TC-TRD-11 |
| R-TRD-09 | 9.4 | 2.6 | TC-TRD-12 |
| R-TRD-10 | 7.3, 13 | 4.6, 4.8 | TC-UI-04 |
| R-SEC-01..09 | 11 | 1.1, 1.3, 2.7, 5.6 | TC-SEC-01..10 |
| R-UI-01..08 | 13 | 4.1–4.11 | TC-UI-01..10, TC-ZMD-04 |
| R-NFR-01..07 | 14, 15 | 0.2, 5.4 | TC-NFR-01..07 |
| R-SUB-01..06 | – | 0.2, 5.6, 5.7 | TC-SUB-01..04 |
