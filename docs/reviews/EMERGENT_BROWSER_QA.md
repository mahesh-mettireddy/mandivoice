# MandiVoice V1: independent browser QA (Emergent)

- **Build under test:** `integration/v1-candidate` @ `fe0f1cbd56ca4521cc1b2c8d40a5ec497a8c46b7`, unmodified application code
- **Date:** 2026-12-13 (IST)
- **Preview:** `https://mandivoice-review--2rz4uofy.preview.emergentagent.com`. The app runs with `PUBLIC_BASE_URL` set to this exact URL, behind a loopback nginx that forwards the exact public `Host`. The app's Host/Origin pinning and its "ignore forwarding headers" policy are unchanged.
- **Database:** disposable PostgreSQL 16.16, migrations `001`–`007`, bundled snapshot `mandi-2026-11-29.jsonl.gz` (SHA-256 `aa0be123…1626cfe`, 5,700 observations). No synthetic market data.
- **Providers:** none configured (no Google voice, no Vertex AI, no live Agmarknet).
- **Role:** independent reviewer. AntiGravity remains the only writer of application code. Every finding below is a report, not a patch.

## Demo accounts (disposable DB only)

All accounts are throwaway records in the disposable database, with locality declared as Salem HO, Salem, Tamil Nadu (PIN 636001). Passwords are not published. An earlier revision of this file printed a shared demo password. That password was rotated on 2026-12-13 (each account now has its own random password, stored with argon2id), and every session issued before the rotation was revoked. The old value no longer signs in (`INVALID_CREDENTIALS`). Credentials for judges are handed over privately, outside the repository.

| Username | Role | Purpose |
|---|---|---|
| `demo_farmer_arun` | Farmer | Lot A: Tomato 300 kg at ₹30/kg |
| `demo_farmer_bala` | Farmer | Lot B: Tomato 400 kg at ₹28/kg (sold in this run) |
| `demo_buyer_chitra` | Buyer | Goal: Tomato 500 kg, cap ₹16,000 |

## 1. Two-party commercial journey: PASS

Each party ran in its own Playwright browser context (separate cookie jars) against the HTTPS preview.

| Step | Observed | Result |
|---|---|---|
| Farmer registration with a declared locality | Directory has no row for PIN 636001, so the user declared it. Sidebar shows "Farmer · Salem HO" | PASS |
| Historical market lookup in the produce form | "See local wholesale reports" shows Historical references only | PASS |
| Draft → publication | "Save private draft" creates a Draft card (potential gross ₹9,000 / ₹11,200). Publishing needs a separate review card ("Buyers can see this lot… No sale is agreed") | PASS |
| Buyer goal and multi-supplier allocation | Plan: 400 kg × ₹28 (Bala) + 100 kg × ₹30 (Arun) = **₹14,200**, unused **₹1,800** of ₹16,000. Cheapest first, both lots compatible | PASS |
| Supplier selection → partial consent → offer | Choosing Bala's lot (400 of 500 kg) first asks for independent-purchase consent (shortfall 100 kg). The offer itself is a second review: 400 × ₹27 = **₹10,800** | PASS |
| Sending ≠ approving | After sending, the offer shows "Buyer · not approved · Seller · not approved" | PASS |
| Counteroffer | Seller counters at ₹27.50 → terms v2, **₹11,000**. The review shows the previous terms, and its banner says "previous approvals and consent no longer apply" | PASS |
| Stale response | The buyer, still on v1, clicks "Review terms" → `409` and the banner "This record changed. Refresh and review the latest details." After refresh the v2 terms appear, and consent is requested again | PASS |
| Independent bilateral approvals | Buyer approves → `PENDING_OTHER_PARTY` ("Buyer · approved · Seller · not approved"). Seller approves → `COMMITTED` | PASS |
| Exactly one agreement | DB: 1 agreement, qty 400, rate 2,750 paise, total 1,100,000 paise, terms_version 2. The `agreements_check` constraint enforces total = qty × rate | PASS |
| Inventory | Lot B 400 → **0 kg, SOLD_OUT**, version 2. Lot A untouched at 300 kg, PUBLISHED | PASS |
| Money and goal | Buyer plan: Agreed 400 kg · ₹11,000, Remaining 100 kg · ₹5,000 (₹16,000 − ₹11,000). Farmer Earnings: 400 kg · ₹11,000, "1 agreements · before expenses, payment unverified" | PASS |
| Receipts, Orders, History | Both Orders lists show the same single row (400 kg × ₹27.50 · ₹11,000, View receipt). Both My History timelines show the full decision trail (publish, submit, consent, counter, approve, commit) | PASS |

Screenshots (real, from this run): [publish review](../img/v1/qa/farmerA_review.jpg) · [buyer plan](../img/v1/qa/buyer_plan.jpg) · [partial consent](../img/v1/qa/buyer_consent.jpg) · [counteroffer review](../img/v1/qa/counter_review.jpg) · [stale 409](../img/v1/qa/stale.jpg) · [final approval](../img/v1/qa/final_approval.jpg) · [committed](../img/v1/qa/agreed.jpg) · [buyer orders](../img/v1/qa/buyer_orders.jpg)

## 2. Secure preview: PASS (with one platform caveat)

| Check | Result |
|---|---|
| Cookie emitted by the app | `mv_session; HttpOnly; Secure; SameSite=lax; Max-Age=28800; Path=/`, host-only |
| Cookie as received by the browser through the preview edge | `HttpOnly; Secure; SameSite=None; Partitioned`. **The Emergent/Cloudflare preview edge rewrites SameSite** so the preview can run inside an iframe. CSRF tokens and exact-Origin checks still apply. This does not reflect the app's production behavior |
| Host = exact public host | 200 |
| Host = `evil.example.com`, or the public host with `.evil.com` appended | 403 `INVALID_HOST` |
| `X-Forwarded-Host` spoof (wrong Host + correct forwarded host) | 403. Forwarding headers are not trusted |
| Origin = exact HTTPS origin | accepted |
| Origin = foreign site, `http://` scheme of the same host, `null`, or missing | 403 `INVALID_ORIGIN` |
| Logout without CSRF token | 403 |
| Session isolation | Two sessions for the same buyer plus one farmer session. Logging out session 1 makes it `AUTH_REQUIRED`, while session 2 and the farmer stay valid. Browser contexts never showed the other user's identity or data |
| Wrong password | `INVALID_CREDENTIALS` (no account enumeration) |

## 3. UI matrix

| Area | Result |
|---|---|
| Desktop 1280 px | All journey screens usable. The Wishu panel stays docked |
| Mobile 390 px (touch) | No horizontal overflow in en/hi/te. The bottom nav has Home / Find produce / Wishu / My Plan / More. [en](../img/v1/qa/mobile_en.jpg) · [hi](../img/v1/qa/mobile_hi.jpg) · [te](../img/v1/qa/mobile_te.jpg) |
| Hindi / Telugu | Navigation, headings and actions are translated, and Noto Sans Devanagari / Telugu load from the app origin. Still English: commodity names (e.g. "Tomato"), status enums (`ACTIVE`, `PUBLISHED`, `SOLD_OUT`), and several Find-produce / review-card strings. This matches the open native-speaker-review obligation |
| Pagination | `/history/timeline?limit=3`: 9 entries in 3 disjoint pages, `next_cursor` absent on the last page. A tampered cursor gives `INVALID_INPUT`. The UI Next/Latest buttons only appear above the default page size, so they were not reached with this data |
| Error states | 409 stale (above), 403 Host/Origin, 401 after logout, 422 `INVALID_INPUT` on a bad history category, 429 (below) |

## 4. Findings for AntiGravity

### F1: Shared rate-limit bucket behind any proxy (Medium)

**Cause.** `adapters/identity_http.py::_limit` keys on `request.client.host`. `bootstrap/serve.py` runs uvicorn without proxy headers, which is deliberately safe. So behind any reverse proxy (the preview nginx, Cloud Run's front end, a load balancer) the peer is the proxy, and *every* visitor shares one bucket.

**Evidence.** In the disposable DB, every registration from four separate browser contexts and from curl landed in `digest(["register","127.0.0.1"])` (7 attempts). Every login landed in `digest(["login","127.0.0.1"])` (13 attempts). The 61st registration from *any* user inside a 15-minute window gets `429` for *all* users.

**Safe correction (do not raise or disable limits).** Derive the client address only from a configured trusted proxy. For example, set `TRUSTED_PROXY_IPS` to the exact proxy address or CIDR (empty by default, so current behavior is unchanged). Then run uvicorn with `proxy_headers=True, forwarded_allow_ips=<that list>`, or add a small middleware that takes the right-most `X-Forwarded-For` hop not in the trusted list, and only when the TCP peer itself is trusted. Apply it to the client address only. Host and Origin pinning must keep using the exact `Host` header and must never read `X-Forwarded-Host`.

### F2: Combined test run fails 3 tests with 429 (Low, test harness)

**Reproduction.** `PYTHONPATH=backend:. backend/.venv/bin/pytest -q tests/unit tests/integration` on a fresh test DB gives **200 passed, 3 failed** (`test_wishu_history.py::test_residual_deadline_rolls_back[False]`, `::test_residual_locale_and_expired_replay`, `::test_residual_oversized_multipart_file`). Each fails with `assert 429 == 200` at registration. The same file alone passes **36/36**. Running the suite again inside the same 15-minute window raises the failures to 23.

**Cause.** The integration `TestClient`s pin `client=("127.0.0.1", 50000)` (or default to one peer), so the whole run shares the single 60-per-15-minute registration bucket from F1. `test_wishu_history.py` runs last and exceeds it.

**Safe correction (tests only).** Give each test module, or each registered user, its own loopback peer (e.g. `127.0.0.N`; first confirm that the loopback-cookie check accepts every address in `127.0.0.0/8`, not just `127.0.0.1`). Alternatively, add an autouse fixture that deletes from `auth_attempts`, guarded so it only runs against a disposable test database. Keep one dedicated test that asserts the 61st registration returns 429.

### F3: CSP blocks one inlined font subset (Low)

**Cause.** Vite's default `build.assetsInlineLimit` (4 KiB) inlines `plus-jakarta-sans-cyrillic-ext-wght-normal.woff2` (1,716 B) as `url(data:font/woff2;base64,…)`. The CSP has no `font-src`, so it falls back to `default-src 'self'`, which blocks `data:`. Chromium logs "Loading the font 'data:font/woff2…' violates the following Content Security Policy directive". The other subsets and the Devanagari/Telugu fonts are separate files and load normally.

**Smallest safe correction.** Change the build, not the policy. In `frontend/vite.config.ts` set `build.assetsInlineLimit: (file) => (file.endsWith('.woff2') ? false : undefined)`, so every font ships as a same-origin file. That leaves the CSP untouched; do not add external font hosts. A slightly larger alternative would be `font-src 'self' data:`, but it is not needed.

### F4: Minor UX and localization observations (Low)

- Review-card titles show raw action keys in lower case ("publish listing", "send offer", "independent purchase consent", "approve offer").
- The review banner "Pending · 13 Dec 2026, 9:48 am IST" shows the review's expiry time without saying so.
- After "Refresh offers" resolves a stale 409, the red "This record changed" banner stays visible even though the latest data is now shown.
- Status enums and commodity names are not localized in hi/te (see section 3).

### Platform-only (not app defects)

- The preview edge injects Cloudflare's analytics beacon and an inline script. The app's `script-src 'self'` correctly blocks both, and the resulting console violations come from the platform.
- The `SameSite=None; Partitioned` cookie rewrite (section 2).

## 5. Off-script black-box checks (2026-12-13, round 2)

These ran against the HTTPS preview, partly through the API (same cookies, CSRF and Origin as the browser) and partly through the UI. Extra throwaway accounts: `qa_farmer_devi`, `qa_buyer_xavier`, `qa_buyer_yamuna`. The script is kept outside the repo.

| Check | Steps | Result |
|---|---|---|
| Insufficient stock at offer time | 150 kg offer on a 100 kg lot. 1 kg offer on a sold-out lot | Refused (`409`), nothing created. **The message is wrong, see F5** |
| Insufficient stock under a race | Two buyers each offer the full 100 kg and both approve, then the seller approves both offers in parallel | **1 `COMMITTED`, 1 `409 STALE`.** Lot 100 → 0 kg `SOLD_OUT` (version 2). A third party trying to review the loser's offer gets `404` |
| Budget constraint | Goal 100 kg, cap ₹1,000, lot at ₹30/kg | Plan allocates 33 kg = ₹990 (budget gap 67 kg). 34 kg (₹1,020) and 100 kg are refused for both consent and offer. 33 kg passes. Through the UI, the 33 kg offer reaches the send review |
| Buyer-cap privacy | Seller views the goal-linked 33 kg offer: list, thread and approval-review card | No `budget`, cap value, goal id, consent, shortfall or unused budget in any seller payload. The buyer-only "Shortfall If Other Lots Fail" line appears only on the buyer's cards |
| Duplicate submission | 5 parallel APPROVE decisions with distinct `Idempotency-Key`s, plus one replay of the first key | 1 decision recorded (`replayed:false`) and 5 replays. Exactly one approval is stored |
| Deficit recovery | After 400 kg committed, View plan re-allocates the remaining 100 kg | Offer to Arun 100 kg × ₹30. Seller approves, then the buyer approves (fresh reviews of v1) → `COMMITTED`. Goal reaches 500 kg · ₹14,000. Buyer and seller receipts are field-for-field identical |

DB cross-check after all runs: 3 agreements (₹11,000, ₹3,000, ₹2,500). For every lot, initial − remaining equals the agreed quantity (Bala 400, Arun 100, Devi 100).

### F5: Over-stock and over-budget refusals show "This record changed" (Medium, UX)

**Reproduce (buyer):**
- Find produce → Prepare independent offer on a 200 kg lot → quantity 250 → Review offer.
- Or My Plan → View plan → Prepare offer → quantity 34 against a ₹1,000 cap at ₹30/kg → Review purchase.

**Actual:** API `409 {"code":"STALE"}`, and the UI shows "This record changed. Refresh and review the latest details." Refreshing changes nothing, and the user is never told the available stock or the budget limit ([over-budget](../img/v1/qa/overcap_stale_message.jpg), [over-stock](../img/v1/qa/overstock_stale_message.jpg)).

**Expected:** a specific, localized reason, e.g. `INSUFFICIENT_STOCK` ("Only 200 kg available") and `BUDGET_EXCEEDED` ("This exceeds your remaining budget of ₹1,000"). The quantity input `max` is 1,000,000. It could use the lot's remaining stock as its limit.

**Safety is unaffected:** nothing is created in either case.

### F6: A losing offer stays `OPEN` on a sold-out lot (Low)

After the race above, Xavier's 100 kg offer on the now `SOLD_OUT` lot still lists as `OPEN`, and any attempt to act on it returns `409 STALE`. Suggest moving it to a terminal state (e.g. `UNAVAILABLE`) when the lot sells out, or labelling it as such.

## 6. Remaining blockers (unchanged by this review)

Live Agmarknet refresh (A06: secret access works, provider network connectivity fails, per owner evidence) · integrated in-app Google voice not verified (A01/A02/A13) · Vertex AI interpretation not verified · native-speaker hi/te review · the acceptance obligations still marked NOT_RUN in `docs/implementation/STATUS.md`.

## 7. Retest of candidate `69dd26cff0a807d99c44555c012020187937c8a5` (2026-12-13)

**Environment.** Separate git worktree, new database `mandivoice_candidate` (migrations + the same snapshot, 5,700 observations) and a local-only port. The HTTPS preview and its database were not touched. No Google or Vertex credentials were configured.

**Changed application paths** (`fe0f1cb..69dd26c`): CSP `font-src 'self' data:`; Gemini prompt rules and `temperature: 0`; a strict `available_until` check in the Wishu tools; localized Offers / Find produce strings; Latest/Next paging for seller drafts and listings. Identity, rate limiting, commerce and agreements are unchanged.

### Reported by AntiGravity (not reproduced here)

- 204/204 backend tests, split across runs.
- 23/23 Playwright C1 checks.
- 13/13 live Gemini structured turns.
- Synthetic-audio Google STT/TTS round trip.

Emergent did not configure providers, so the live Gemini and voice claims remain **AGY evidence only**.

### Observed independently

| Check | Result |
|---|---|
| Combined `pytest tests/unit tests/integration`, fresh test DB with snapshot | **201 passed, 3 failed**. The 3 `test_wishu_history.py` tests fail with `429` at registration (line 41). Re-running in the same window gives 20 failures. **F2 persists** |
| CSP font | Header now `font-src 'self' data:`, with no font violation in the console. **F3 resolved** (via the narrow CSP option; the build-setting fix was not used) |
| Produce paging (51 drafts) | API: 50 + 1, no overlap, no cursor on the last page. UI: Next → 1 draft, Latest → 50, and the listing section stays intact. **PASS** ([screenshot](../img/v1/qa/cand_produce_page2.jpg)) |
| Find produce / offer dialog in Hindi | Strings localized. Minor: concatenated word order ("के लिए प्रस्ताव: Tomato", "तक उपलब्ध 23 Dec"). Commodity names stay English |
| Counteroffer and stale | Seller counters 24.00 → 24.50 (v2). The buyer acting on v1 gets `409 STALE`. **PASS** |
| Duplicate submission | 5 parallel buyer approvals of v2: 1 recorded, 4 replayed. **PASS** |
| Insufficient stock race | The seller approves two full-lot offers in parallel: exactly 1 `COMMITTED` (100 kg × ₹24.50) and 1 `409`. Lot 0 kg, `SOLD_OUT`. **PASS** |
| Matching records | The buyer's and seller's `GET /agreements/{id}` responses are identical. **PASS** |
| F1 shared rate-limit bucket | Code unchanged. **Persists** |
| F5 over-stock / over-budget message | 150 kg on a 100 kg lot → `409 STALE`, shown in Hindi as "विवरण बदल गए। ताज़ा जानकारी की जाँच करें।" **Persists** ([screenshot](../img/v1/qa/cand_hi_overstock_stale.jpg)) |
| F6 losing offer stays `OPEN` | The losing buyer's offer is still `OPEN` on the sold-out lot. **Persists** |
| F4 minor UX | Not re-run (unchanged files) |
