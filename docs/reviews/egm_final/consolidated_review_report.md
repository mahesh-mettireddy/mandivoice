# EGM consolidated review: MandiVoice submission (2026-11-30)

**Target:** `README.md`, the page judges read first, checked against the specs, test logs, audits, demo script, deck and code.
**Mode:** consolidated (no stops between stages). The README has no implementation-plan section, so Stage 9 (implementation readiness) did not apply.
**Reviewers:** seven fresh-context Goldfish sub-agents. Stages 5, 6 and 7 ran together, because no file was edited between them. Stage 8 ran after the fixes.
**Retry:** the Stage 6 reviewer could not open its persona file outside the workspace, so it was re-run with the persona passed in the prompt.
**Independence:** these are fresh-context reviews. They are not human reviews.

## Stage reports
- `stage5_zoom_out.md`: 0 Blocker, 12 Major, 6 Nit
- `stage5_inventive_catalyst.md`: 0 Blocker, 4 Major, 3 Nit
- `stage6_comprehension.md`: 0 Blocker, 12 Major, 4 Nit
- `stage7_design_critic.md`: 0 Blocker, 6 Major, 4 Nit
- `stage7_structural.md`: 0 Blocker, 5 Major, 6 Nit
- `stage7_style.md`: 1 Blocker, 13 Major, 22 Nit (the Blocker is in `docs/DEMO_SCRIPT.md`)
- `stage8_intermediate_zoom_out.md`: after the fixes, 0 Blocker, 3 new Major, 6 Nit. Verdict: "close, not fit to submit yet", because of the three Majors below.

## Prioritized actions and what was done

| Priority | Action | Raised by | State |
|---|---|---|---|
| 🔴 Blocker | Demo script told the presenter to use a live English microphone and also to say speech was "only tested with synthetic audio" | Style 23 | Fixed: the script now says "English speech is working in this recording. Hindi and Telugu ... only tested with synthetic audio" |
| 🟡 Major (code) | Saying "cancel the trade" while a trade is pending gave a generic error, although the README promises an approval card | Design critic F1 | Fixed in `services/proposals.py`, with a test (card first; trade cancelled only after the tap). Built into Docker at `6b93d2b`. Not exercised live in a browser. |
| 🟡 Major (code) | On a Docker VM under 6 GB, the Hindi and Telugu voices were never downloaded on a fresh install | Design critic F2 | Fixed in `models/manager.py` and `api/app.py`: every voice is downloaded, and only preloaded voices are warmed into memory. Tested; confirmed in the container's download list. |
| 🟡 Major | Test counts and run counts not backed by the run log | Zoom-out F1, critic F3, structural 1, Stage 8 N1 | Fixed: README and deck cite only numbers in `docs/TEST_PLAN.md` (116 backend at `6b93d2b`; demo rehearsal 4 of 4 in two runs at `c9dfd88`) |
| 🟡 Major | "No human speaker tested" conflicted with the independent audit's English microphone pass | Stage 8 N2 | Fixed: "No language has been validated with human speakers on the current build", plus the audit's earlier result |
| 🟡 Major | Changes not committed; runs did not name a commit | Stage 8 N3 | Fixed: committed and pushed; the run log names `6b93d2b` |
| 🟡 Major | Latency range was optimistic | Zoom-out F4, catalyst 1 | Fixed: 4 to 23 s warm, 55 to 75 s cold, with conditions |
| 🟡 Major | First-start time understated; no judge quick path | Zoom-out F7, catalyst 3, structural 3 and 4 | Fixed: numbered "Run it (for judges)" with "Wait for Ready" and about 5 minutes |
| 🟡 Major | Memory needs unclear; the default Docker setting gives the slow path | Comprehension 5, catalyst 2 | Fixed: recommend 6 GB, with the setting path |
| 🟡 Major | Terms undefined: synthetic, experimental, unavailable, terms hash, approval card, simple rules, visitor | Comprehension 2 to 4, 7, 8, 11 | Fixed in the README |
| 🟡 Major | Unavailable languages are selectable and processed | Design critic F4 | Disclosed in the README |
| 🟡 Major | Typed and transcribed text is stored with the account | Design critic F5 | Disclosed in the README |
| 🟡 Major | Audit score shown without the later verdict | Zoom-out F10, comprehension 9 | Fixed |
| 🟡 Major | Unused cloud key `GEMINI_API_KEY` contradicted "no API key" | Zoom-out F12, Stage 8 N4 | Removed from compose, `.env.example` and config |
| 🟡 Major | Compliance register still said 2 GB and "unverified" for verified items | Zoom-out F9, structural 2 | Fixed in `docs/HACKATHON_COMPLIANCE.md` |
| 🟢 Accepted | Price fast path that skips the model for plain price questions | Catalyst 1 | Post-hackathon. The README discloses the latency instead |
| 🟢 Accepted | Saved llama.cpp prompt state, to cut start-up time | Catalyst 3 | Post-hackathon |
| 🟢 Accepted | Run small Whisper first and fall back to the large model | Catalyst 2 | Post-hackathon |
| 🟢 Open | Non-Docker run and the before-Ready window are not covered by a recorded run | Stage 8 N5, N6 | Labelled in the README as designed and covered by tests, not timed |
| 🟢 Open | Full 17-test browser run cannot finish cleanly on this machine | Test log | Disclosed. The voice test passes alone |

## Verdict
After the fixes, the README, demo script, deck and compliance file match the recorded evidence. Two product bugs found by the review are fixed and tested. Two things remain that no document fix can change, and both are disclosed: no human speaker has validated any language on the current build, and the app is slow on a 4-core CPU. The submission is fit to record and submit with those disclosures. It is not a validated multilingual voice product.
