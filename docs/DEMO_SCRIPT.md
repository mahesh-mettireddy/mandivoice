# Demo video script (under 3 minutes)

## Before recording
1. `docker compose up`, then **wait for Ready**: the line above the microphone reads "Ready · Tap and speak". On a 4 GB Docker VM this takes several minutes after a first start. Let it sit idle for one more minute.
2. Use an empty database so earlier test accounts do not appear in search: `docker compose down`, remove the data volume (`<project>_mandi-data`), `docker compose up -d`, wait for Ready again.
3. Open two windows at http://localhost:8000: a normal one (seller) and a private one (buyer). Register both beforehand in the Account tab (seller language Telugu, buyer Hindi, both Hyderabad).
4. Microphone allowed in the normal window. Quiet room.

## Rules for what is said
- Read the card on screen. Say the numbers it shows, not numbers from this script. Prices and report dates can differ from the rehearsal.
- A price from 29 November is "reported on 29 November", not "today's". The card says Recent or Today. Read that word.
- Every commitment is a tap. Say "tap Approve" each time.
- English is the only language shown by microphone. Hindi and Telugu are typed.
- Say once: "Hindi and Telugu speech recognition is experimental. It was only tested with synthetic audio, not with human speakers."
- Waiting while "Thinking" may be cut. Put a caption "waiting time shortened" on every cut. Do not cut or change a reply.

## Timeline

| Time | Screen | Say / do |
|---|---|---|
| 0:00-0:10 | Terminal, then the app | "MandiVoice, a voice-first market agent. One `docker compose up`, no API key." Show both containers healthy and "Ready". |
| 0:10-0:50 | Talk tab, English, real microphone | Tap the mic, say "What is the tomato price in Hyderabad", tap stop. Show the heard text. Read the card: crop, place, price **per kg** (and per quintal), freshness and **report date**, number of markets, "reported market prices, not buyer offers", source Agmarknet via api.dharun.dev, retrieved time. Open "Show steps": the language model chose `get_market_prices`, code ran it. Rehearsal: transcript exact, ₹18 per kg, Hyderabad, report date 29 Nov, planner 4 to 12 s, whole answer 14 to 24 s after stop. |
| 0:50-1:00 | Language menu | Show English, Hindi and Telugu marked Experimental, the rest not available. Say the experimental sentence. |
| 1:00-1:30 | Window 1: seller, Telugu, typed | Type: నా దగ్గర 500 కిలోల టమాటా ఉంది, కిలో 22 రూపాయలకు అమ్మాలి. Read the draft card: 500 kg, ₹22 per kg, total ₹11,000. **Tap Approve** to publish. (Rehearsal: card in about 18 s.) |
| 1:30-2:05 | Window 2: buyer, Hindi, typed | Type: मुझे 300 किलो टमाटर चाहिए, विक्रेता ढूंढो. Show the match with its **listing reference**. Tap "New offer": 300 kg is already filled in. Set the price to 20. **Tap Approve** on the one offer card. (Rehearsal: match in about 9 s.) |
| 2:05-2:35 | Window 1: Deals | The offer is in the inbox. Tap Accept. One approval card appears. **Tap Approve** (seller approves the trade). Window 2, Deals: the pending trade shows the same terms, 300 kg at ₹20, total ₹6,000. **Tap Approve** (buyer approves). Status becomes Committed. |
| 2:35-2:55 | Both windows | Open the receipt in each. Show the same total. Show the seller's listing: 500 kg before, now 200 kg. Say "no payment was processed". |
| 2:55-3:00 | Close | "The model proposed. Both people approved. Hindi and Telugu speech is experimental." |

If the microphone mishears, the app shows "I could not hear that clearly" or "I may have misheard", and puts the words in the box. Show that, fix the words, and send. Do not cut it.
