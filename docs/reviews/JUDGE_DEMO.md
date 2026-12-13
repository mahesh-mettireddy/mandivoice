# MandiVoice V1: judge demonstration (verified paths only)

Every step below was performed on the HTTPS preview on 2026-12-13 and checked in the database. Nothing here depends on Google voice, Vertex AI or live market feeds, none of which is verified. Market prices are the bundled historical snapshot dated 2026-11-29.

- **Preview:** `https://mandivoice-review--2rz4uofy.preview.emergentagent.com`
- **Accounts:** `demo_buyer_chitra` (buyer), `demo_farmer_bala` and `demo_farmer_arun` (farmers). Passwords are handed over privately, not in this repository.

## 5-minute walkthrough

| # | Who | Click path | What the judge sees | Evidence |
|---|---|---|---|---|
| 1 | Farmer | Produce → Add produce → "See local wholesale reports" | A private draft first. Publishing needs a separate review card ("No sale is agreed"). Price context is labelled Historical | ![](../img/v1/qa/farmerA_review.jpg) |
| 2 | Buyer | My Plan → goal "Tomato · 500 kg", cap ₹16,000 | **Multi-supplier allocation:** 400 kg × ₹28 (Bala) + 100 kg × ₹30 (Arun) = ₹14,200, with ₹1,800 unused. Cheapest compatible lots come first, and the cap is never exceeded | ![](../img/v1/qa/buyer_plan.jpg) |
| 3 | Buyer | Prepare offer on Bala's lot → Review purchase | A partial purchase (400 of 500 kg) needs explicit consent that shows the 100 kg shortfall. Sending the offer is a separate review, and **sending is not approving** | ![](../img/v1/qa/buyer_consent.jpg) |
| 4 | Farmer Bala | Offers → Counteroffer ₹27.50 | Terms v2, ₹11,000. The card says previous approvals and consent no longer apply | ![](../img/v1/qa/counter_review.jpg) |
| 5 | Buyer | Acting on the old screen | `409`: "This record changed. Refresh and review the latest details." Stale terms can never be approved | ![](../img/v1/qa/stale.jpg) |
| 6 | Buyer, then farmer | Review terms → Approve, on each side | **Fresh approvals of the current version:** state goes `PENDING_OTHER_PARTY` → `COMMITTED` | ![](../img/v1/qa/final_approval.jpg) |
| 7 | Both | Orders | **Exact agreement:** 400 kg × ₹27.50 = ₹11,000 (stored as 1,100,000 paise, and the database requires total = qty × rate). Bala's lot drops to 0 kg, `SOLD_OUT` | ![](../img/v1/qa/agreed.jpg) |
| 8 | Buyer | My Plan → View plan | **Deficit recovery:** the plan re-allocates the missing 100 kg to Arun (₹3,000), then seller and buyer each approve terms v1 | ![](../img/v1/qa/recovery_plan.jpg) |
| 9 | Both | Orders → View receipt | **Matching receipts:** buyer and seller receipts are identical (100 kg × ₹30 = ₹3,000, terms v1, committed 10:48 am IST). The goal closes at 500 kg · ₹14,000 | ![](../img/v1/qa/receipt_buyer.jpg) ![](../img/v1/qa/receipt_seller.jpg) ![](../img/v1/qa/goal_complete.jpg) |

## Talking points backed by evidence

- **Exactly-once commitment:** two buyers raced for the same 100 kg lot and the seller approved both in parallel. Result: 1 `COMMITTED`, 1 `409`, stock 0, never negative.
- **Duplicate submission:** 5 parallel APPROVE clicks with distinct idempotency keys gave 1 recorded decision and 4 replays. Replaying the same key returns the original result.
- **Buyer-cap privacy:** the seller's offer list, offer thread and approval card contain no budget, cap, goal id, unused budget or shortfall.
- **Budget cap is enforced on the server:** the plan stops at 33 kg (₹990) under a ₹1,000 cap, and 34 kg (₹1,020) is refused.

## Do not demo

Voice (in-app voice is not verified), Vertex AI interpretation, live market refresh (A06 blocked), payments, logistics. The over-stock and over-budget error message is misleading (F5 in the QA report). Show that the refusal works, but don't dwell on the message.
