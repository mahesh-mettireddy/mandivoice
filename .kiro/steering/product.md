# MandiVoice — Product Steering

MandiVoice is a voice-first commerce agent for Indian farmers, traders and small businesses. A user speaks a goal in their language. The agent finds real market prices, helps create a listing or purchase need, finds a counterparty, supports negotiation, and records a trade only after both people approve identical terms.

Built for the Scaler × Wispr Flow hackathon, theme "Livelihoods and Small Business". Deadline 2026-11-30 23:59 IST (confirmed by organizer emails). Public repo: https://github.com/mahesh-mettireddy/mandivoice, licence Apache-2.0.

**Voice-first is the primary capability and is never sacrificed to the deadline.** At least one language must be validated end to end (real microphone ASR, model-chosen tool through the validator, spoken reply) before submission. Visitors can ask market prices by voice under rate limits. After both parties approve a trade, each may consent to share a phone number with the other. Work is delivered as vertical slices (`tasks.md` §0.2).

## Source of truth
- Requirements: `.kiro/specs/voice-to-deal/requirements.md`
- Design: `.kiro/specs/voice-to-deal/design.md`
- Tasks: `.kiro/specs/voice-to-deal/tasks.md`
Supporting docs in `docs/` point to these and must not contradict them.

## Product rules (non-negotiable)
1. **Zero mock data.** The running app contains no fabricated prices, users, buyers, offers, transactions, approvals, analytics or scripted agent replies. Fixtures exist only under `backend/tests/` and `frontend/tests/`. An empty marketplace is a normal state: say so and offer to publish a listing or requirement.
2. **Humans decide.** The model proposes. Deterministic code validates and executes. Publishing, offers, trade preparation, cancellation and approval need the user's authenticated tap. Final trade commit needs independent approval by both parties of identical terms. Voice is not identity verification.
3. **Honest data.** Market prices are wholesale reference prices from Agmarknet, never buyer offers. Show source, observation date and freshness. Call a price "current" only if its date is today in IST. If data is unavailable, say so.
4. **Honest languages.** 12 target languages. A language is `verified` only after a recorded evaluation (R-LANG-02). Otherwise it is `experimental` or `unavailable` and is labeled that way everywhere.
5. **Honest claims.** README, deck and video claim only what was run. Record claims and evidence in `docs/HACKATHON_COMPLIANCE.md`.
6. **Out of scope:** payments, logistics, legally binding contracts, notifications, KYC.

## Users and tone
- Users may have limited digital literacy. Prefer speech, large controls, short sentences, local-language labels, and no typing beyond registration.
- Speak plainly. Say what was found, what is missing, and what the next tap does. Never hide a failure.

## Flagship workflow ("Voice-to-Deal")
Price discovery → listing or requirement → matching → offer and counteroffer → bilateral approval → atomic commit with inventory update → receipt → history. The scenario in requirements §16 must work with any commodity, quantity, user, location and phrasing.
