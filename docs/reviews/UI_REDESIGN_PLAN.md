# UI/UX review and redesign plan (2026-11-30, 18:45 IST)

Screenshots reviewed: the running app at http://localhost:8000. Talk home, Talk with a price answer, Market and Deals at 1440×900; Talk home at 390×844. Files are in `.shots/before/`, which is not committed.

## Verdict: the concern is legitimate

The app works and is accessible: large targets, no overlap, localized, with honest labels. It does not look like a product. It looks like a chat-app template, and it hides what the backend does.

| # | Problem | Evidence in the screenshots |
|---|---|---|
| 1 | Generic layout: sidebar, slogan banner, three suggestion chips and a bottom text box. This is the default layout of most AI chat clones. Nothing on screen says crop, market, India or voice. | Talk home, desktop and phone |
| 2 | A voice-first product where voice looks secondary. The mic is a 52 px circle beside a text field about 15 times its size. | Composer row |
| 3 | The first screen is mostly empty or decorative. The banner is about 30% of the height and does nothing. About 40% of the desktop canvas is blank. | Talk home, desktop |
| 4 | The backend's strengths are invisible. These are: local Whisper and Qwen3 on this machine, the model choosing from a narrowed list, code building the arguments, Agmarknet provenance, and the two-person approval with a terms fingerprint. They sit behind an underlined "Show steps" link and a collapsed "Activity" bar. | Answer screen |
| 5 | The price card reads like a debug dump. It has "Middle price · per kg", a lone "markets 3" box at 30% width, raw ISO dates (`2026-11-29`, `2026-11-30T13:10:38.279Z`) and four lines of small licence text. There is no picture of the price range. | Answer screen |
| 6 | The chat bubbles are rough. The user bubble is cut off at the top, "Edit and resend" is an underlined link inside a dark bubble, and the reply sentence repeats the card. | Answer screen |
| 7 | Deals, signed out, is one sentence and one button on an empty page. The most distinctive feature (both people must approve the same terms) is never explained. | Deals |
| 8 | There is almost no motion. Listening, thinking and speaking have no visual life, so a voice product does not look like it is listening. | All screens |
| 9 | One font, Noto Sans, at similar weights everywhere. Only the ₹18 has presence. | All screens |
| 10 | One green on beige: safe, and close to stock "agri" styling. | All screens |

## Proposed design: "Mandi at dawn"

**Theme source:** the colours of a wholesale market at dawn. Turmeric heaps, red chillies, green leaves, jute sacks and dark soil, plus a government-data blue for provenance.

| Role | Colour | Use |
|---|---|---|
| Night soil | `#0F1F18` | The dark "stage" behind the voice orb |
| Jute paper | `#F6F1E6` | Page background |
| Leaf | `#1E7A4C` | Primary action, approve, success |
| Turmeric | `#F2A900` | Voice, energy, the live state |
| Chilli | `#D2432A` | Recording, stop, warnings |
| Monsoon indigo | `#2E4A7D` | Data source and provenance chips |

**Type:** Bricolage Grotesque for headings and prices, with tabular figures. Noto Sans, Noto Sans Devanagari and Noto Sans Telugu for body text, kept because they cover the three scripts.

| Surface | Change |
|---|---|
| Talk home | A dark stage with a large **voice orb** in the centre. It breathes when idle. When listening, its rings follow the real microphone level (Web Audio analyser). It orbits while the assistant is thinking and shows equalizer bars while speaking. Language pills sit beside it in native script (English, हिन्दी, తెలుగు). Typing is kept, below the orb, as the secondary input. Three example cards with crop illustrations replace the chips. A strip names what runs on this computer: "Whisper speech · Qwen3 local AI · Agmarknet prices · two-key deals". |
| Agent pipeline | A live strip for each answer: Heard → Understood → Checked → Fetched → Answered. Each step lights up with its real timing and tool name, taken from the trace. It never shows prompts, ids or arguments. |
| Price card | A "price ticket". Crop in the local script and in English, a place chip, a large **₹18 / kg** with ₹ per quintal below, and a min–median–max range bar. The date reads as "Reported 29 Nov · 1 day old", not ISO. It shows the market count and a source chip ("Agmarknet · Govt of India") that opens the provenance. Markets appear as a small bar list. |
| Approval card | A "two-key" ticket. Terms on a perforated ticket, a short fingerprint of the terms hash, and two seals (Seller, Buyer) that stamp in when each person approves. |
| Deals, signed out | An animated five-step explainer (List → Match → Offer → Both approve → Receipt) above the sign-in button. |
| Motion | 150–400 ms ease-out, staggered entrances, a count-up on the price, and stamp animations. All of it switches off under `prefers-reduced-motion`. |
| Kept | Every role and `data-testid` the tests use, the no-overlap and 320 px layout rules, and the honest language and data labels. |

## Estimate and risk
- **Time:** about 2.5–3 hours to build. Then screenshot checks at 1440, 390 and 320 px, a rerun of the demo rehearsal, and a Docker rebuild.
- **Time left:** about 5 hours before 23:59 IST, and the video still has to be recorded after this.
- **Blocker:** uncommitted changes from another session. As of 18:42 there are 24 modified files and 835 changed lines, with the last edit at 16:28. They touch `Talk.tsx`, `index.css`, `App.tsx`, `audio.ts` and the backend agent (streaming turns, a direct price path). The redesign rewrites the same frontend files. I have not touched them.
