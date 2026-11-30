# Demo video script (under 3 minutes after cutting waiting time)

The hackathon limit is 3 minutes. The plan below ends at 2:50 to leave room.

## Before recording
1. Give Docker 6 GB of memory if you can (Docker Desktop → Settings → Resources → Memory). It still works with 4 GB, only slower.
2. Start with an empty database so test accounts do not appear in search: `docker compose down`, then `docker volume rm <folder-name>_mandi-data`, then `docker compose up -d`.
3. **Wait for Ready.** The status line next to the microphone button reads "Ready · Tap and speak". After the models are downloaded this takes about 5 minutes on a 4-core laptop. Then wait one more minute with the page idle.
4. Open two windows at http://localhost:8000: a normal one (seller) and a private one (buyer). Register both beforehand in the Account tab: seller language Telugu, buyer language Hindi, both state Telangana, district Hyderabad.
5. Allow the microphone in the normal window. Record in a quiet room.

## Rules for what is said
- Read the card on screen. Say the numbers it shows, not numbers from this script.
- Say the report date from the card. Call a price "today's" only if the card says Today. Otherwise say "reported on" and the date.
- Every commitment is a tap. Say "tap Approve" each time.
- English is the only language used with the microphone. Hindi and Telugu are typed.
- Say this sentence once: "English speech is working in this recording. Hindi and Telugu speech recognition is experimental: it was only tested with synthetic audio, not with people. No language is marked verified."
- Waiting while "Thinking" may be cut out. Show the caption "waiting time shortened" on every cut. Never cut or change a reply.

## Timeline

| Time | Screen | Say / do |
|---|---|---|
| 0:00-0:10 | Terminal, then the app | "MandiVoice, a voice-first market assistant. One `docker compose up`, no API key." Show both containers healthy and "Ready". |
| 0:10-0:45 | Talk tab, English, real microphone | Tap the mic. Say "What is the tomato price in Hyderabad". Tap stop. Show the heard text. Read the card: crop, place, price per kg, freshness, report date, number of markets, source. Say: "These are reported market prices, not buyer offers." Point at the steps under the answer (Heard, Understood: Direct price lookup, Checked, Ran). Say: "For a clear price question, code recognises it and calls the price lookup directly, without the language model. For listings and deals the local model suggests the step and code checks it." |
| 0:45-0:55 | Language menu | Show English, Hindi and Telugu marked Experimental, the others not available. Say the experimental sentence. |
| 0:55-1:25 | Window 1: seller, Telugu, typed | Type: నా దగ్గర 500 కిలోల టమాటా ఉంది, కిలో 22 రూపాయలకు అమ్మాలి. Read the approval card: quantity, price per kg, total. The steps above it say "Waiting for your tap": nothing is published yet. Say "tap Approve" and tap it. The listing is published. |
| 1:25-1:55 | Window 2: buyer, Hindi, typed | Type: मुझे 300 किलो टमाटर चाहिए, विक्रेता ढूंढो. Show the match and its listing reference. Tap "New offer". The quantity the buyer asked for is filled in. Set the price to 20. Say "tap Approve" and tap it on the one offer card. |
| 1:55-2:25 | Window 1, Deals, then window 2, Deals | Seller: the offer is in the inbox. Tap Accept. One approval card appears. Say "the seller approves" and tap Approve. Buyer: the pending trade shows the same quantity, price and total. Say "the buyer approves the same terms" and tap Approve. The status becomes Committed. |
| 2:25-2:45 | Both windows | Open the receipt in each window and show the same total. Show the seller's listing: the remaining quantity went down by what was sold. Say: "No payment is made in this app. Pickup and payment are arranged by the two people." |
| 2:45-2:50 | Close | "Code and the model proposed. Both people approved. Hindi and Telugu speech recognition is experimental." |

## If something goes wrong
- If the microphone mishears, the app says "I could not hear that clearly" or "I may have misheard" and puts the words in the text box. Show this, fix the words, and send. Do not cut it out.
- If the first request shows "No connection to the server", tap Send again. Mention it in the video if it happens on camera.

## Rehearsal notes (do not read aloud)
Automated rehearsal on 2026-11-30 against the same Docker stack, with a synthetic English microphone and typed Telugu and Hindi:
- **English lookup:** heard text "What is the tomato price in Hyderabad?". Card ₹18 per kg (₹1,800 per quintal), Hyderabad, 3 markets, report date 29 November 2026. The model step took 4 to 12 s, and the card came 14 to 24 s after stop.
- **Trade:** seller card about 18 s, buyer match about 9 s. Total ₹6,000 for 300 kg at ₹20. Stock went from 500 kg to 200 kg.
