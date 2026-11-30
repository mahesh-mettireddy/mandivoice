# Demo video script (2:50, one take, waits narrated)

The hackathon limit is 3 minutes. This plan ends at about 2:50. Every wait in the app has a line to say about what is running inside, so you don't need to cut. If you do cut a wait, show the caption "waiting time shortened". Never cut or change a reply.

## 1. Set up before recording (about 10 minutes, not recorded)

1. **Stack:** open http://localhost:8000 and wait until the status line next to the microphone button reads **"Ready · Tap and speak"**. Then leave the page idle for one more minute.
2. **Recorder:** use OBS Studio (Display Capture, Desktop Audio and Mic) or the Windows 11 Snipping Tool screen recorder. Record the whole screen at 1920×1080 or 1280×720. **Turn on system audio** so the app's spoken reply is heard. Headphones stop the reply from echoing into your mic.
3. **Window 1, seller** (normal Chrome window, http://localhost:8000):
   - Language menu (top right): choose **తెలుగు (Telugu)**.
   - Tap the last tab, **సైన్ ఇన్** (Sign in), then **ఖాతా సృష్టించండి** (Create account).
   - Handle `ravi_farmer`, name `Ravi`, a password of 8+ characters, state **Telangana**, district **Hyderabad**. Leave the phone number empty.
   - Tap the first tab (Talk). Switch the language menu to **English**. This is where you start.
   - Allow the microphone when Chrome asks. Tap the mic once, then tap again to stop, so the permission prompt does not appear on camera.
4. **Window 2, buyer** (Chrome **private** window, Ctrl+Shift+N, http://localhost:8000):
   - Language menu: **हिन्दी (Hindi)**. Create an account: handle `sunita_trader`, name `Sunita`, state **Telangana**, district **Hyderabad**.
   - Stay on the first tab, **बोलें** (Talk).
5. **Text to paste:** open Notepad with these two lines, so you paste rather than type on camera:
   - Seller: `నా దగ్గర 500 కిలోల టమాటా ఉంది, కిలో 22 రూపాయలకు అమ్మాలి`
   - Buyer: `मुझे 300 किलो टमाटर चाहिए, विक्रेता ढूंढो`
6. **Terminal:** open PowerShell in the repo folder with `docker compose ps` typed but not run.
7. **Do not rehearse inside the app.** A rehearsal creates a real listing that the buyer would find on camera. If you do rehearse, reset first (section 4).

## 2. Rules for what you say

- Read the card on screen. Say the numbers it shows, not the numbers in this script.
- Call a price "today's" only if the card says **Today**. Otherwise say "reported on" and the date on the card.
- Each commitment is a tap. Say "I tap Approve" each time.
- The microphone is used in English only. Hindi and Telugu are typed (pasted).
- Don't say "verified" about any language. All three are **experimental**.

## 3. Timeline

| Time | Screen | Do | Say |
|---|---|---|---|
| **0:00–0:15** | Terminal | Run `docker compose ps`. Two containers show as healthy. | "This is MandiVoice, a voice-first market assistant for Indian farmers and small traders. It runs with one `docker compose up`: two containers, the app and a local Qwen3 language model. No API key, no GPU, no cloud AI." |
| **0:15–0:22** | Window 1, Talk, English | Show the welcome screen with "Ready". | "Small growers usually learn the price from the buyer. Government mandi prices exist, but on websites built for reading and typing. So you just ask." |
| **0:22–0:30** | Window 1 | Tap the big orb or the mic. Say clearly: **"What is the tomato price in Hyderabad?"** Tap the mic again to stop. | (your question is the audio) |
| **0:30–0:42** | Window 1, steps showing "Heard… Listening" | Wait for the card. | **Gap line:** "Whisper turns my speech into text on this server. No audio is stored. These steps (Heard, Understood, Checked, Ran, Answered) are the agent's real pipeline with real timings, not an animation." |
| **0:42–1:00** | Window 1, price card | Point at the price, the place, the date, the number of markets. Tap the **Agmarknet · Govt of India** chip. Let the spoken reply play. | "Tomato in Hyderabad, [price] rupees a kilo, reported on [date] across [N] markets. These are wholesale reference prices from Agmarknet, not buyer offers, and every card shows its source and date. Look at 'Understood: Direct price lookup': a clear price question skips the language model entirely, and code calls the price tool." |
| **1:00–1:08** | Window 1, language menu | Open the menu. Show English, Hindi and Telugu marked Experimental and the others Not available. Pick **తెలుగు**. | "Twelve languages are listed. English, Hindi and Telugu work but are experimental, tested only with synthetic audio, not with real speakers. We don't call any of them verified." |
| **1:08–1:12** | Window 1, Telugu | Paste the seller line in the text box and tap **పంపండి** (Send). | "Ravi is a Telugu-speaking farmer. He wants to sell 500 kilos of tomato at 22 rupees." |
| **1:12–1:30** | Window 1, steps with "Understood: Local AI" | Wait for the approval card. | **Gap line:** "This turn goes to the Qwen3 model on the CPU. Code first narrows what Ravi is allowed to do right now. The model answers with just two words, a goal and one allowed action, and a grammar forces that format. Code, not the model, takes 500 kilos and 22 rupees from his words, validates them, and computes the total." |
| **1:30–1:40** | Window 1, approval card | Point at quantity, price, total, and the step "Waiting for your tap". Tap green **ఆమోదించు** (Approve). If a price warning box appears, tick it first. | "He asks a bit above the market middle; the buyer can negotiate. The model never publishes anything. Nothing goes live until Ravi taps Approve. I tap Approve: the listing is live." |
| **1:40–1:45** | Window 2, Hindi | Switch to the private window. Paste the buyer line and tap **भेजें** (Send). | "Sunita is a buyer who speaks Hindi. A second account, in a private window." |
| **1:45–1:55** | Window 2, waiting | Wait for the match card. | **Gap line:** "She asks for 300 kilos and to find sellers. She sees the listing, the crop, the price and a listing reference. She never sees Ravi's phone number or anyone's private data." |
| **1:55–2:08** | Window 2, match card | Tap **नया प्रस्ताव** (New offer). The quantity is already 300. Set the price to **20**. Tap **मंज़ूर करें और भेजें…**, then on the approval card tap **मंज़ूर करें** (Approve). | "She offers 20 rupees a kilo for 300 kilos. Again it's a card with exact terms, and she taps Approve to send it." |
| **2:08–2:20** | Window 1, Deals | Tap the third tab, **ఒప్పందాలు** (Deals). The offer is in the inbox. Tap **అంగీకరించి ఒప్పందం సిద్ధం చేయండి** (Accept and prepare trade). On the two-key card, tap **ఆమోదించు**. | "Ravi accepts. This is a two-key approval: 300 kilos at 20 rupees, total 6,000. The terms are frozen by a hash, so if any number changes, the approval is rejected. Ravi turns his key." |
| **2:20–2:32** | Window 2, Deals | Tap the third tab, **सौदे** (Deals). The pending trade shows the same terms. Tap **मंज़ूर करें**. The status becomes committed. | "Sunita sees the identical terms and turns the second key. Only now is the trade recorded, in one database transaction: trade, stock change, receipt and audit log together." |
| **2:32–2:44** | Window 2, then Window 1 | Tap **रसीद #…** (Receipt) in window 2. Switch to window 1, Deals: tap **రసీదు #…** and show the listing now at **200 kg**. | "Both get the same receipt, and Ravi's stock went from 500 to 200 kilos. No payment happens in the app; pickup and payment are arranged by the two people." |
| **2:44–2:52** | Window 1 | Return to Talk. | "The model suggests, code checks, people decide. MandiVoice is open source on GitHub under Apache 2.0." |

**If you run long**, cut in this order: the source chip tap (0:50), the seller's receipt (keep only the 200 kg stock), then the language menu segment. Say the experimental sentence at the Telugu step instead.

## 4. Reset the marketplace (only if you rehearsed or need a second take)

Run in PowerShell from `c:\Users\Admin\Dev\_fresh`:

```
docker compose -p fresh down
docker volume rm fresh_mandi-data
docker compose -p fresh up -d
```

Models are kept, so nothing downloads again. Wait for "Ready" (about 5 minutes), then register both accounts again (section 1, steps 3 and 4).

## 5. If something goes wrong on camera

- **The mic mishears:** the app says "I could not hear that clearly" or "I may have misheard" and puts the words in the text box. Fix the words and tap Send. Keep it in the video and say "it shows what it heard and lets me fix it".
- **"No connection to the server" on the first request:** tap Send again.
- **A wait goes past about 25 s:** the app switches to simple keyword rules and says so. Say "the model was slow, so the app fell back to plain rules and told me".
- **The approval card says the terms changed:** ask again; a new card appears. That is the terms check working.

## Rehearsal notes (do not read aloud)
Automated rehearsal on 2026-11-30 against the same Docker stack, with a synthetic English microphone and typed Telugu and Hindi:
- **English lookup:** heard text "What is the tomato price in Hyderabad?". Card ₹18 per kg (₹1,800 per quintal), Hyderabad, 3 markets, report date 29 November 2026. On the final build this question uses the direct price path (ADR-024), so the wait is mostly speech recognition.
- **Trade:** seller card about 18 s, buyer match about 9 s. Total ₹6,000 for 300 kg at ₹20. Stock went from 500 kg to 200 kg.
- On the final build (`cc0ba2c`) the 4-test demo rehearsal and 10 layout checks passed (14 of 14).
- Smoke check at 22:40 IST after the final restart (empty marketplace): typed "tomato price in Hyderabad" answered in 2.3 s through the direct path, live data dated 2026-11-30 (freshness Today), median ₹14.50 per kg across 6 markets. Asking ₹22 and offering ₹20 stay inside the 0.5×–2× band, so no price warning is expected.
