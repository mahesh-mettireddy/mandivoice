# Product Requirements Document (summary)

Authority: `.kiro/specs/voice-to-deal/requirements.md`. This document gives product context and does not restate acceptance criteria.

## 1. Problem
Small farmers and traders in India often sell through intermediaries and have uneven access to current market prices. Most commerce software expects reading, typing and menu navigation in English or a few languages. Voice in the user's language lowers that barrier. (Statistics on farmer income, literacy or smartphone use are not cited here; add cited figures in the deck, not from memory.)

## 2. Product
MandiVoice is a personal commerce representative. The user speaks a goal. The agent looks up real mandi prices, drafts a listing or a purchase need, finds a counterparty on the platform, helps negotiate, and records an agreement only after both people approve the same terms.

## 3. Target users
| Persona | Need | Key feature |
|---|---|---|
| Seller (farmer, small trader) | know a fair reference price, list produce, reach a buyer | price card, voice listing, approvals |
| Buyer (trader, shop, small business) | find produce in a quantity near them | requirement, match cards, offers |
| Helper (family member, FPO staff) | set up the account for someone with low digital literacy | simple registration, big controls |

## 4. Value
- Understands the objective in the user's language, not a form.
- Uses genuine Agmarknet reference prices and shows their date and source.
- Keeps people in control: every commitment is an explicit tap on exact terms.
- Leaves an auditable record: receipt, history, trace of tool actions.

## 5. Scope (Round 2)
In: price discovery; listing; requirement; matching; negotiation; bilateral approval; committed trade; inventory update; receipt; history; English/Hindi/Telugu as target verified languages; experimental support for nine more languages.
Out: payments, logistics, legal contracts, notifications, KYC, logistics pricing, ratings, public price forecasts.

## 6. Success measures for the first release
1. A fresh clone starts with one command and shows a working app.
2. Two real users complete the flagship scenario with no hard-coded data.
3. The demo video shows real tool calls, real data and an honest limitations note.
4. Every claim in the submission has evidence.
Adoption and market metrics are not measurable in this phase and are not claimed.

## 7. Cold start
The marketplace starts empty by design. The product handles this by (a) giving value without counterparties (price discovery works for visitors), (b) turning "no match" into an offer to publish a listing or requirement, (c) showing the inbox on login. Real adoption requires seeding with real users (go-to-market: FPOs, mandi associations, local trader groups); the product will not fabricate liquidity.

## 8. Go-to-market (for the deck; to be validated, not asserted)
- Wedge: free price intelligence in local languages with voice.
- Channels to test: farmer producer organizations, agricultural extension workers, mandi trader associations, local-language WhatsApp communities.
- Dependencies to disclose: Agmarknet data availability, open models, user device microphone permissions, language-quality evaluation.
- Revenue ideas (unvalidated): small commission on committed trades once payments exist; business tooling for traders. None is implemented.

## 8a. Known product gaps (from review)
- **Handover.** A committed trade ends in a receipt and an agreement record. Parties are told to arrange pickup and payment directly. The app has no chat; the optional contact sharing (R-TRD-11) is P1. Until then the product delivers an agreement record, not a finished handover, and the deck must say so.
- **Solo evaluation.** Judges must be able to try the scenario alone: normal window as user A, private window as user B (R-UI-08).
- **Phones.** Voice needs HTTPS or localhost; mobile voice is not claimed until tested over HTTPS.
- **Password friction.** Handle + password is hard for low-literacy users; a helper may set it up. PIN or OTP options are deferred.
- **No notifications.** Counterparties see offers when they open the app (inbox). A "matching postings" inbox item is P1.
- **Units.** Dozen, piece, bag and regional units are not supported; only kg, quintal, tonne.

## 9. Risks
Cold start; Telugu/Hindi speech quality; reliance on a third-party data mirror; low-literacy password friction; legal status of platform-recorded agreements; trust and fraud once real money flows. See `docs/reviews/EGM_REVIEW.md`.
