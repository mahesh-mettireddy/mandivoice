# Wishu dispatch coverage

Role and target are independent guards. Model input uses ModelRequest and returns ModelInterpretation. Stored task identity includes revision. The server checks ownership, generation, and current terms in the final transaction. A prepared review needs a separate human decision. Pending names remain in the frozen vocabulary and are excluded from the runtime registry. This matrix records code paths, separate from live acceptance.

| Role | Tool | Target and input | Domain and card |
|---|---|---|---|
| Both | profile_read | current session | profile projection → PROFILE |
| Both | market_reference | named crop, registered locality | market_data → MARKET |
| Both | history | account or selected agreement | history or receipt → HISTORY or RECEIPT |
| Both | inbox | account | activity → ACTIVITY |
| Both | offer_read | list or selected offer | list_offers or offer_state → OFFER |
| Both | prepare_counter | selected offer, Counter | counter → REVIEW |
| Both | prepare_agreement_review | selected offer, Existing | review → REVIEW |
| Seller | seller_draft_patch | new or selected draft, DraftFields or DraftPatch | draft or patch → PRODUCE_DRAFT |
| Seller | prepare_publish | current draft, Review | publish → REVIEW |
| Seller | own_stock | optional crop | listings → STOCK |
| Seller | discover_demand | optional crop | browse → DEMAND |
| Seller | earnings | account | owner aggregate → COMPARISON |
| Seller | prepare_reject | selected offer, Existing | review → REVIEW |
| Seller | prepare_close | selected listing, Review | change → REVIEW |
| Seller | prepare_replace, prepare_renew | selected owner listing with current version | full replacement or date-only extension → REVIEW |
| Seller | compare_offer | selected current offer or entered terms | COMPARISON |
| Buyer | goal_patch | new or current goal, GoalInput or GoalPatch | create or patch → GOAL |
| Buyer | plan | active goal | procurement.plan → PLAN |
| Buyer | preview_recovery | goal, GoalPatch | preview → PLAN |
| Buyer | goal_progress | goal | get_goal → GOAL |
| Buyer | clone_goal | goal revision | clone → GOAL |
| Buyer | search_supply | optional crop | listings → SUPPLY |
| Buyer | prepare_partial_consent | selected listing and goal, GoalTerms or selected offer, Existing | request_consent or review → REVIEW |
| Buyer | prepare_offer | selected listing and goal, GoalOffer | linked → REVIEW, one current unbound grant for a partial lot, distinct explicit decision |
| Buyer | prepare_withdraw | selected offer, Existing | review → REVIEW |
| Buyer | quote_plan | current quote batch | quotes.plan → PLAN |
| Buyer | quote_batch_prepare | explicit private crop, supplier and quoted terms | create or append to draft → QUOTE_BATCH |
| Buyer | prepare_demand | explicit public terms and expiry | demand.publish → REVIEW |
| Buyer | compare_expenses | private cost inputs | COMPARISON |
