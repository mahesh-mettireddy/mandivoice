# Final EGM review: consolidated findings and actions (2026-11-30)

Three fresh-context Goldfish reviewers read the final build (`e1838c6`) independently:
- `final_zoom_out.md`: claims, docs and demo script against the code (1 Blocker, 10 Major).
- `final_ui_design_critic.md`: the redesigned UI (1 Blocker, 10 Major).
- `final_code_review.md`: code diff since the last review (0 Blocker, 3 Major).

The author (Elephant) applied the fixes below. Applying them is not independent review, and the fixes were not re-reviewed by a fresh reviewer.

## Blockers
| Id | Finding | Action |
|---|---|---|
| ZO-B1 | Demo script says the model chose the price lookup; the final build skips the model for that question. | Fixed. `DEMO_SCRIPT.md` now says code recognises a clear price question and calls the lookup directly. The backend records this step as planner `direct` (was `rules`), shown as "Direct price lookup". ADR-024 added. |
| UI-B1 | Tapping Reject showed an approval (green seal, "Approve" notice). | Fixed. `ApprovalCard` uses the server's returned status (`REJECTED`, `FAILED`, `EXECUTED`). Not covered by a new browser test (time); type check and build pass. |

## Majors
| Id | Finding | Action |
|---|---|---|
| ZO-M1 | Deck had old planner score and stale model claims. | Fixed: 31/35 actions and goals, 126 backend tests, 14/14 browser tests, ASR models, grammar answer. PDF re-exported and text checked. |
| ZO-M2 | README stated an unmeasured Docker speed for Hindi/Telugu. | Fixed: states the measured 21 to 29 s outside Docker and that 6 GB Docker is unmeasured. Same in MODEL_EVALUATION. |
| ZO-M3 | README test summary predated the redesign. | Fixed: cites 14/14 on `e1838c6`. |
| ZO-M4, UI-M6 | "Terms fingerprint" was not a fingerprint anyone could compare. | Removed from the approval card. |
| ZO-M5, UI-M3 | Pipeline mislabelled what ran. | Fixed: `direct` and `correction` labels; README says only the first planning step and first tool are kept. |
| ZO-M6 | Direct price path had no decision record. | ADR-024 added, including the R-LANG-04.1 trade-off. |
| ZO-M7 | Claims register and gate stale. | Partly fixed: 125→126, LangGraph removed, gate items ticked where true, owner items marked not done. Not every new README claim has its own register row. Accepted for the deadline. |
| ZO-M8 | Bricolage Grotesque missing from notices. | Fixed. |
| ZO-M9 | llm start command changed after the last full-stack run. | Stack rebuilt and checked after this commit; see TEST_PLAN run log. |
| ZO-M10 | Welcome orb did nothing when tapped. | Fixed: tapping the orb starts or stops the mic; the labelled mic button stays the accessible control. |
| UI-M1 | "Ran ✓ Publish listing" before anything was published. | Fixed: gated tools show "Waiting for your tap" with no tick. |
| UI-M2 | Denied or failed tools showed "Allowed" and "Ran ✓". | Fixed: "Not allowed" and "Did not finish" states. |
| UI-M4 | "Heard ✓" while still transcribing. | Fixed: Heard is active ("Listening…") while transcribing. |
| UI-M5 | "Two-key approval" on single-party cards. | Fixed: trade cards only. |
| UI-M7 | Price age used the browser's date. | Fixed: age counted against today in IST; "today" only when freshness is `today`. |
| UI-M8 | Price counted up from ₹0 in a live region. | Fixed: count-up removed. |
| UI-M9 | Welcome tiles skipped the experimental label. | Fixed: tiles say experimental, and the composer shows the experimental notice when the language is not verified. |
| UI-M10 | Touch targets below 48 px. | Fixed: listed controls set to `min-height: 3rem`. |
| CR-M1 | `ASR_CPU_THREADS` not passed by compose. | Fixed. An empty value falls back to the default (`_int` catches `ValueError`). |
| CR-M2 | No test for a model action outside the allowed list. | Added `test_planner_rejects_an_action_outside_the_allowed_list`. |
| CR-M3 | design.md and planner docstring still said JSON schema. | Fixed. |

## Nits
Applied: UI-N1 to N3 (welcome copy), N5 (stray aria-label), N8 (Approve button contrast), hero pulsing dot removed (N9, part), ZO-N1 to N3 and N5 (README wording).
Not applied for the deadline: the remaining nits in the three reports, including English-only tool labels in the pipeline (UI-N4), raw arguments under "Show steps" (UI-N10) and the TEST_PLAN table layout (ZO-N11).

## Checks after the fixes
- `ruff check .`: pass. `mypy app/domain app/tools --strict`: pass.
- `pytest tests`: 126 passed.
- `tsc --noEmit`: pass. `vite build`: pass.
