# Final UI review: design critic (Goldfish, fresh context)

Scope: commit e1838c6 "UI redesign 'Mandi at dawn'", reviewed as `git diff c740193 e1838c6 -- frontend`, plus the backend code the UI depends on (`backend/app/agent/loop.py`, `backend/app/agent/actions.py`, `backend/app/tools/registry.py`, `backend/app/services/pending.py`, `backend/app/api/deal_routes.py`).
Persona: `design_critic.md` (REVIEW mode). Standard: `feature-spec-standard.md`. The standard is written for specification documents and has no UI checklist, so the product and engineering steering rules were the yardstick.
Method: static reading only. Nothing was run: no app, no tests, no Docker. This is a single reviewer's reading, not an independent test.

## What is wrong

### Blocker

**B1. Tapping Reject makes the approval card show an approval.** `frontend/src/components/ApprovalCard.tsx:38`, `:111`, `:125`
`status` is computed as `result ? "EXECUTED" : d.status`. A reject response is `{"status": "REJECTED"}` (`backend/app/services/pending.py`, the `decision == "reject"` branch), so after Reject the card still switches to `EXECUTED`. The user then sees:
- the green `notice-ok` box with the text `t("approve")` ("Approve"), because a reject has no `confirmation`;
- the new "Your approval" seal flipping to a green tick with a stamp animation;
- `data-status="EXECUTED"`.

The server state is correct, but the screen tells the person they approved something they rejected. That breaks "humans decide" on the very card that is supposed to make the decision clear. The logic was already there before this commit. The redesign made it worse by adding the seal and the stamp animation. The e2e test cannot catch it, because it only asserts `EXECUTED` after Approve (`frontend/tests/e2e/demo_rehearsal.spec.ts`).
Fix: `const status: string = result?.status ?? d.status;`, then turn the seal on only when `status === "EXECUTED"`. The existing `REJECTED` branch (`:126`) will then render. Add one Playwright step that taps Reject and expects `data-status="REJECTED"`.

### Major

**M1. The pipeline says "Ran ✓ Publish listing" when nothing was published.** `frontend/src/components/Pipeline.tsx:48-49`
GATED tools (publish_listing, publish_requirement, submit_offer, submit_counteroffer, prepare_trade, cancel_pending_trade) only create a pending approval (`backend/app/agent/actions.py`, `execute`, `authz_decision="approval_required"`, `status="pending_approval"`). The finished pipeline still marks "Ran" as done, with a green tick and the label "Publish listing · 3 ms", directly above the card that asks for the tap. A judge will read this as "the agent published it". That is the opposite of the product's main claim.
Fix: when `tool.authz === "approval_required"`, set `pipe_ran` to `todo` or `active` with the detail "Waiting for your tap" (a new key in all three languages), and do not show a tick.

**M2. Denied and failed tool calls show "Checked: Allowed" and "Ran ✓".** `frontend/src/components/Pipeline.tsx:48-49`
Any `authz` value other than `approval_required`, including `denied` (`backend/app/tools/registry.py`, `run_tool`), is rendered as "Allowed". Any `status`, including `error`, is rendered as done. The pipeline therefore shows a denied, validation-failed or errored call as a clean success.
Fix: map `authz === "denied"` to "Not allowed" and `status === "error"` to a failed state (a `data-state="failed"` style plus a label). Show `error_code` only in the raw trace.

**M3. The "Understood" label names the wrong planner when the language model is down or when a correction ran.** `frontend/src/components/Pipeline.tsx:44`
The backend uses `planner: "rules"` for both the direct price lookup and the rules fallback used when the LLM is unavailable. It uses `"correction"` for crop corrections (`backend/app/agent/loop.py`). The finished pipeline labels every non-LLM, non-guard step that ran a tool as "Direct price lookup". So a fallback `create_listing` or a correction-triggered `search_sellers` is labelled "Direct price lookup", and the user is never told that the model was skipped. `out.llm_available` is returned but not stored in `m.turn` (`frontend/src/screens/Talk.tsx:78`). The finished pipeline also reads only `planner[0]` and `trace[0]`, so in a multi-tool turn the second tool never appears.
Fix: store `llm_available` in `turn`, label `rules` as "Simple rules" when it is false, and add "Correction" for `correction`. Better still, have the backend emit `planner: "direct"` for the direct path so the label matches the live pipeline (`loop.py` already computes `path = "direct"`). Show the last tool, or all tools, rather than only `trace[0]`.

**M4. "Heard ✓" is shown while speech is still being transcribed.** `frontend/src/components/Pipeline.tsx:35` with `frontend/src/screens/Talk.tsx:227`
During `/api/voice/transcribe`, `voice` is true and the activity list is empty. The live pipeline then shows "Heard" as done and "Understood: Working…" as active, but at that point the system has not heard anything yet and the agent has not started.
Fix: pass `transcribing` to `Pipeline`. While it is true, render `pipe_heard` as `active` and the later steps as `todo`.

**M5. "Two-key approval" is printed on every approval card, including single-party ones.** `frontend/src/components/ApprovalCard.tsx:74`
Listing publish, buying-need publish and offers each need one tap from one person. Labelling them "Two-key approval" (and "दो-चाबी मंज़ूरी", "రెండు-తాళాల ఆమోదం") misstates what the next tap does. A farmer may think publishing waits for someone else.
Fix: show the `two_key` kicker only when `s.kind === "trade"`. Use `approval_title` for the other kinds.

**M6. The "Terms fingerprint" cannot be checked by anyone.** `frontend/src/components/ApprovalCard.tsx:40`, `:77`
The fingerprint is the first 8 characters of this pending action's `args_hash`, which is different for each party. It is neither the trade's `terms_hash` that both people approve nor the hash printed on the receipt (`frontend/src/screens/History.tsx`, "hash {terms_hash}"). The counterparty's TradeCard shows no fingerprint at all. The badge suggests a cross-check between the two parties that does not exist, and it puts an internal hash on a card meant for low-literacy users.
Fix: remove it before the demo. The alternative is to show the first 8 characters of `terms_hash` on the trade approval card, the TradeCard and the receipt, so both people see the same code.

**M7. The price card's "today" uses the browser's date, not IST.** `frontend/src/components/MarketCard.tsx:24-30`, `:91`
`daysOld` compares the observation date with the browser's local midnight. The freshness badge comes from the server, which uses IST (`backend/app/domain/market.py`, `freshness`). A viewer outside IST, or one near midnight, can see the badge "Recent" next to "Reported 29 Nov · today", or the badge "Today" next to "1 day old". The product rule says a price may be called "today" or current only when its date is today in IST.
Fix: have the server return `age_days` alongside `freshness` and display that. If that is not possible, compute "today" in the `Asia/Kolkata` time zone with `Intl.DateTimeFormat`. Never let the age text say "today" unless `fresh === "today"`.

**M8. The price counts up from ₹0 inside a live region.** `frontend/src/components/MarketCard.tsx:6-21`, `:78`, with `frontend/src/screens/Talk.tsx:183`
`useCountUp` starts at 0, so the first frame shows "₹0" and every frame after that shows a made-up intermediate price, for 650 ms. The card sits inside `aria-live="polite"`, so screen readers may announce those intermediate values. A screenshot or video frame can also catch a wrong price. That conflicts with honest data, and with rule 9 that confirmations of price come from stored values.
Fix: drop the count-up. If the motion is kept, put the animated number in an `aria-hidden` span with the real `rupees(median)` in an `sr-only` sibling, and start from the final value whenever a screenshot test runs.

**M9. The language claims on the welcome screen skip the "experimental" label.** `frontend/src/i18n_ui.ts:8` (and the Hindi and Telugu versions at `:33`, `:57`), `:5`, rendered at `frontend/src/screens/Talk.tsx:205`
The tile "Whisper hears you: Speech to text in English, Hindi and Telugu" and the hero line "Ask the mandi. In your language." are shown to every visitor. `backend/app/resources/language_status.json` marks en, hi and te all as `experimental`. The experimental status appears only in the header picker, and `experimental_notice` is defined in `i18n.ts` but rendered nowhere. Product rule 4 requires the label everywhere a language is claimed.
Fix: change the tile to "Speech to text in English, Hindi and Telugu (experimental)". Render `t("experimental_notice")` in `composer-notes` when the current language status is not `verified`.

**M10. Touch targets shrank below 48 px.** `frontend/src/index.css:139`, `:143`, `:298`, `:307`, the `.btn-quiet` rule, `:242`, `:245`, `:106`
The previous build used `min-h-12` (48 px) for Listen, Show steps, Edit and resend, and the receipt link. The new sizes, at a 16 px root, are:

| Control | Selector | New size |
|---|---|---|
| Listen, Show steps, receipt link | `.pill-btn` | 41.6 px |
| Edit and resend | `.bubble-link` | 40 px |
| Agmarknet provenance button | `.source-chip` | 33.6 px |
| All markets | `.ticket-toggle` | 44 px |
| Approval "Listen" | `.btn-quiet` | 41.6 px |
| Text box and Send | `.composer-input`, `.send-button` | 46.4 px |
| Language picker | `.language-picker` | 44 px |

The steering asks for large controls for users with limited digital literacy.
Fix: set `min-height: 3rem` on `.pill-btn`, `.bubble-link`, `.source-chip`, `.ticket-toggle`, `.btn-quiet`, `.composer-input`, `.send-button` and `.language-picker`.

### Nit

- **N1.** `frontend/src/i18n_ui.ts:6`: "a local AI that runs on this computer" is false for anyone reaching a hosted instance. "Real Agmarknet prices" is also strong when the data comes from the bundled snapshot. Fix: "runs on the MandiVoice server, no cloud AI" and "Agmarknet mandi prices, with date".
- **N2.** `frontend/src/i18n_ui.ts:9`: "Qwen3 picks the step. A local model chooses one allowed action" is wrong for the direct price lookup and for the rules fallback, and the guard can override the model's choice. Fix: "Qwen3 suggests the step; code checks it".
- **N3.** `frontend/src/i18n_ui.ts:11`: "Nothing is committed until both people approve the same terms" is only true of trades. A listing goes live after one tap. Fix: "No trade is recorded until both people approve the same terms".
- **N4.** `frontend/src/components/Pipeline.tsx:6-11`: `TOOL_LABELS` is English only, so Hindi and Telugu users see "Market prices" and "Publish listing" in a localized pipeline. Fix: move the labels into `i18n_ui.ts`.
- **N5.** `frontend/src/components/Pipeline.tsx:55`: `aria-label="agent steps"` sits on a `div` with no role, so assistive technology ignores it, and the text is English. `frontend/src/screens/Talk.tsx:226` nests a `role="status"` element with an `aria-label` inside the `aria-live` conversation, which can cause duplicate or suppressed announcements. Fix: `role="list"` with `role="listitem"` on each step and a localized label, and drop the inner `role="status"` or its `aria-label`.
- **N6.** `frontend/src/components/VoiceStage.tsx:23`, `:86`, `:90`: with reduced motion on, the canvas draws one frame and never redraws, because `phase` is not in the effect's dependencies. The orb then stays in its idle look while listening. `frontend/src/screens/Talk.tsx` (the `--lvl` loop) still scales the mic button with the input level under reduced motion. Fix: add `phase` to the dependencies when `reduce` is true, and skip the `--lvl` loop when reduced motion is on.
- **N7.** The approval and price cards use very small type for the information that matters: `.term small` at 0.68rem (`index.css`, `.term` rules), `.fingerprint small` at 0.62rem, `.ticket-note` at 0.74rem. The "not buyer offers" disclaimer is in `.ticket-note`. `.pipe-step[data-state="todo"]` at 65 % opacity drops the text to roughly 2.7:1 contrast. Fix: at least 0.8rem for term labels and the disclaimer, and no opacity on text.
- **N8.** `.btn-approve`: white text on a `#2f9a62` to `#1e7a4c` gradient measures about 3.5:1 at the top and 4.3:1 in the middle, which is below 4.5:1 for 16 px bold text. Fix: start the gradient at `#1e7a4c`.
- **N9.** `.fresh-dot` pulses for every freshness state, and `.live-dot` pulses in the hero kicker whatever the readiness. A pulsing dot reads as "live". Fix: animate the dot only when `fresh === "today"`, and drop the hero dot.
- **N10.** `frontend/src/components/MessageBubble.tsx:51`: "Show steps" still prints raw tool arguments as JSON (ids, `parent_offer_id`, and so on). This predates the commit, but it is one tap away in the demo. Fix: hide it behind a dev flag, or print only the tool name, decision, status and time.
- **N11.** `frontend/src/screens/Talk.tsx:72-77` rebuilds `activity` after the turn ends, but the live pipeline is unmounted by then, so this code does nothing. Fix: delete it.
- **N12.** `frontend/src/components/ApprovalCard.tsx:42-48`: the card's Listen button plays a `new Audio` outside `player`. The stop branch therefore never applies, repeated taps overlap, and the object URL is never revoked. The error strings at `:60-62` and `:128` are English only. Both predate the commit.
- **N13.** `frontend/src/audio.ts`, `mr.onstop`: `stopMeter()` runs before the generation check. If a discard is followed quickly by a new start, the old recorder's `onstop` can close the new meter, and the level visual stops. Fix: call `stopMeter()` after `if (current !== generation.current) return;`, or tie each meter to its generation.
- **N14.** `frontend/tests/e2e/demo_rehearsal.spec.ts`: the "one approval card, not a copy" check now counts only visible cards (`filter({ visible: true })`), which allows hidden duplicate cards with live Approve buttons. The date check dropped the ISO date. `niceDate` (`MarketCard.tsx`) shows no year, so a year-old snapshot reads "29 Nov". Fix: assert the total count of approval cards for each `pending_id`, and add the year when the date is not in the current year.
- **N15.** `frontend/src/i18n_ui.ts:40`: in Hindi, `days_old` should be "दिन पुराने" (plural), not the same string as `day_old`.

## What holds up

- The price-warning acknowledgement still gates Approve (`disabled={busy || (warn && !ack)}`), and `acknowledge_price_warning` is still sent.
- Contact sharing is still an explicit, unticked checkbox that shows the number. `shown_phone_hash` is still bound, and the `CONTACT_CHANGED` re-tick path is intact.
- The counterparty's TradeCard still approves on `terms_hash` and passes the share consent.
- The live pipeline shows no prompts or arguments. The tool names it shows are all in `TOOL_LABELS` for the loop-reachable tools.
- The price card shows source, date, freshness, number of markets and the "Reported market prices, not buyer offers" note, with full provenance one tap away.
- The global `prefers-reduced-motion` rule disables CSS animation, and the welcome canvas stops looping.
- No fabricated data was added. The starter chips are prompts the user sends, and the Deals explainer is static copy.

## Verdict

Do not demo this commit as it stands. The consent plumbing survived the redesign: acknowledgement, contact consent and hash binding are all intact. The new visuals, though, tell a different story from what the system did. Rejecting a card shows a green "Approve" with a stamped "Your approval" seal (B1). The pipeline shows "Ran ✓ Publish listing" before anyone has tapped (M1). Denied or failed calls look like successes (M2), and the fallback planner is labelled "Direct price lookup" (M3). B1, M1, M2 and M5 are each a one- to three-line change in `ApprovalCard.tsx` or `Pipeline.tsx`, and together they remove the most visible contradictions of "humans decide". With the deadline about two hours away, fix those first. Then fix M7 (IST "today"), M9 (the experimental label) and M10 (48 px targets, a CSS-only change). Drop the count-up and the fingerprint (M6, M8) rather than repairing them. The nits can wait.
