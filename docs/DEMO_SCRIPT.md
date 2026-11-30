# Demo video script (≤ 3 minutes)

Record the real app at http://localhost:8000 started with `docker compose up`. Use a real microphone. Do not edit numbers or replies. Show the "Show steps" trace at least once.

| Time | Screen | Say / do |
|---|---|---|
| 0:00-0:15 | Terminal, then the app | "MandiVoice is a voice-first market agent for small farmers and traders. It runs from one `docker compose up`, with no API key." Show both containers healthy. |
| 0:15-0:45 | Talk tab, English | Tap the mic and say "What is the tomato price in Hyderabad". Show the heard text, the price card with source, report date and freshness, and the spoken reply. Open "Show steps": the model chose `get_market_prices`, code ran it. |
| 0:45-1:00 | Language menu | Show the status next to each language: English, Hindi and Telugu experimental, the rest unavailable. "We label what is not validated." |
| 1:00-1:40 | Normal window: seller in Telugu | Sign in as the seller. Type or say "నా దగ్గర 500 కిలోల టమాటా ఉంది, అమ్మాలి" then "కిలో 22 రూపాయలు". Tap Approve on the publish card. |
| 1:40-2:20 | Private window: buyer in Hindi | Sign in as the buyer. "मुझे 500 किलो टमाटर चाहिए" then "20 रुपये किलो पर प्रस्ताव दो". Approve. Back in the seller window, counter at 21 and approve. Buyer accepts and ticks phone sharing. |
| 2:20-2:45 | Seller window | Seller approves the trade. Show "Committed", the receipt with the receipt number, the buyer's shared phone, and "No payment was processed". |
| 2:45-3:00 | History tab | "Both sides approved identical terms, stock updated, receipts in both languages. The model proposed; people decided." |

Do not claim Hindi or Telugu speech recognition is validated. If the Hindi or Telugu microphone mishears, say so and type instead. That is the documented fallback.
