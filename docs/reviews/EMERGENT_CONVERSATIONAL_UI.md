# Conversational commerce UI (Emergent, frontend only)

Base: `integration/v1-candidate` @ `211e0aa` (includes PR #4). No backend, schema, API, auth, RBAC, CSRF,
calculation or deployment change.

## What changed
- **Talk about this**: listings, supply lots, plan lots and offers that Wishu returns can be selected in place
  (existing `ui_context` selection, server id + version). Selected rows show *Discussing*.
- **Visible context**: a *Discussing · Listing/Offer · vN* panel above the microphone with clear (×).
  Context is keyed by user, language and record; it is not carried to another account.
- **Which one do you mean?**: when the server answers `error_code: TARGET`, Wishu shows the user's own published
  listings and open offers from the existing authorized list endpoints (latest page only), selectable in one tap.
  Empty state points to My Workspace. No client-side entity resolution.
- **Suggested requests** for the selected record (server vocabulary in EN/HI/TE). They are ordinary typed turns;
  anything consequential still opens a review.
- **Plain-language outcomes** next to the recorded status codes: consent recorded (no offer sent), offer submitted
  (not an agreement yet), waiting for the other party, counteroffer (earlier approvals no longer apply),
  agreement committed, stale, expired, failed, outcome unknown.
- **Beyond the Agreement — MandiVoice Ecosystem**: compact, collapsed strip on receipts (Wishu receipt card and
  Orders receipt). Ten planned services, *Planned · Not active*, no buttons or links.

## Backend-dependent gaps (for Codex)
Measured with typed turns on an isolated runtime using the rules fallback (no Gemini key); recheck with Gemini.
1. **Record reference by voice**: "reject Ramesh's offer", "renew my tomato listing" return `TARGET` instead of
   resolving the record. The UI now offers a picker; true voice resolution needs the server.
2. **Intent bleed with an active draft**: with a produce draft open, "counter at 24 rupees" and
   "close my tomato listing" were applied as draft edits (rate ₹24). Non-binding, but wrong intent.
3. **Not understood as reads**: "show public demand", "who wants to buy tomato", "show my purchase goals",
   "find onion near me", "show my agreements", "open my orders".
4. **No voice tool**: change language/profile, delete history ("delete my history" lists history),
   close a buyer public demand (`prepare_close` handles listings only).
5. Saved drafts, goals and quote batches are resumable but not selectable as `ui_context` kinds
   (server supports `LISTING` and `OFFER` only).

## Verification
- `yarn typecheck`, `vite build`: clean.
- C1 Playwright suite plus new `tests/c1-conversation.spec.ts` (selection, context visibility/clear, TARGET picker,
  account isolation, inactive ecosystem).
- Live Gemini / STT / TTS: NOT_RUN (no provider keys in the isolated runtime).

Screenshots: `docs/img/v1/ui/20-*` to `23-*`.
