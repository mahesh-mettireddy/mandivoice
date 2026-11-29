# Functional Requirements Document (flows and screens)

Authority: `.kiro/specs/voice-to-deal/requirements.md` (ids `R-…`) and `design.md`. This document describes user-visible flows. Acceptance criteria live in the requirements.

## 1. Screens
| Screen | Purpose | Requirements |
|---|---|---|
| Talk | microphone, transcript, text box, inline cards, approvals | R-UI-02, R-UI-03, R-VOICE-01..05 |
| Market | price lookup without login | R-DATA-03, R-DATA-07, R-UI-03.2 |
| Deals | drafts, published listings and requirements, inbox, negotiation | R-MKT, R-NEG, R-UI-04 |
| History | trades, receipts | R-TRD-07, R-TRD-08 |
| Register / Login | account creation | R-AUTH-01, R-AUTH-02 |
| Credits and status | licences, attribution, model readiness, language status | R-LANG-01.4, R-SEC-09, R-UI-05 |

## 2. Flows

### F1 Visitor price query
Visitor opens Market or speaks "tomato price in Hyderabad" → `get_market_prices` → card with min/median/max, number of markets, date, freshness, source, "reference, not an offer". If unavailable: says which sources were tried.

### F2 Sell
Logged-in user speaks quantity, commodity, place → price card → agent asks the asking price if missing (one question) → draft listing card (steppers) → approval card (exact terms, price warning if far from reference) → tap Approve → published.

### F3 Buy
User speaks need → `search_sellers` → `rank_matches` → match cards with reasons. If none: "No matching sellers yet" with offer to publish a requirement.

### F4 Negotiate
Buyer drafts an offer (suggested price shown with basis) → approval card → seller sees it in inbox → counter or accept. Timeline shows all versions.

### F5 Approve and commit
Accept creates a trade card with terms (digits and words). Each party taps Approve on identical terms. When both have approved the same version and hash, the backend commits atomically, reduces inventory, creates the receipt. Each user hears a confirmation in their language, rendered from the stored record.
Trade terms never change. If the recipient counters while a trade is pending, that trade is cancelled with the reason "terms changed", its approvals can never commit anything, and the negotiation continues on the new offer. If the other party taps Reject, the trade is cancelled and the offer is open again.

### F6 Cancel
Either party can cancel a pending trade (confirm tap). The other sees the reason.

### F7 History
"Show my tomato trades" → list from stored records; open a receipt; print.

### F8 Degraded modes
- Models downloading: Market and card actions work; Talk shows readiness and accepts text.
- LLM down: reply "assistant not ready"; cards still work.
- Microphone blocked or insecure origin: explains why; text box works.
- Data unavailable: explicit message.
- TTS not ready: text reply, optional browser voice.

## 3. Message catalog
Template ids and rules: `design.md` §9.4. Each template is rendered per language from stored values. Telugu and Hindi catalogs require fluent-speaker review before the language can be `verified`.

## 4. Language selector behavior
Shows 12 languages with a status badge (`verified`, `experimental`, `unavailable`) read from `language_status.json`. English labels are used where a UI catalog is missing, with a visible notice.

## 5. Accessibility behavior
Large controls, no color-only states, spoken replies with stop/replay, text equivalents everywhere, minimal typing, steppers for number correction.
