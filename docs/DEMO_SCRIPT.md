# Demo video script (≤ 3 minutes)

Record the real app at http://localhost:8000 started with `docker compose up`, after the status line shows the assistant ready (about two minutes on first start). Use a real microphone for English. Do not edit numbers or replies. Show "Show steps" once.

Rules for what is said:
- Say the price report date from the card. Do not call a price "today's" unless the card says Today.
- Every commitment is a tap. Name each approval out loud. Nothing is automatic.
- Phone sharing is a tick box the person chooses on the trade card. It shows only the sharer's own number, and only the other party sees it after both approve.
- English is the only language demonstrated by voice. For Hindi and Telugu, type the sentence and say that speech recognition there is experimental.

| Time | Screen | Say / do |
|---|---|---|
| 0:00-0:15 | Terminal, then the app | "MandiVoice is a voice-first market agent for small farmers and traders. It starts with one `docker compose up`, no API key." Show both containers healthy. |
| 0:15-0:45 | Talk tab, English | Tap the mic and say "What is the tomato price in Hyderabad". Show the heard text, the price card with place, report date, freshness and source, and the spoken reply. Open "Show steps": the model chose `get_market_prices` and code ran it. |
| 0:45-1:00 | Language menu | Point at the status next to each language: English, Hindi, Telugu experimental; the rest not available. |
| 1:00-1:30 | Window 1: seller (Telugu), typed | "నేను 500 కిలోల టమాటా అమ్మాలి" then "కిలో 22 రూపాయలు". Show the draft, then **tap Approve** on the publish card. |
| 1:30-2:10 | Window 2 (private): buyer (Hindi), typed | "मुझे 500 किलो टमाटर चाहिए, विक्रेता ढूंढो". Show the match with its listing reference. Make an offer at 20 and **tap Approve**. In window 1 the seller counters at 21 and **taps Approve**. Back in window 2 the buyer accepts, optionally ticks "share my number", and **taps Approve**. |
| 2:10-2:45 | Window 1 | The seller sees the trade, **taps Approve** on the same terms. Show "Committed", the receipt, "No payment was processed", and the buyer's number only if the buyer ticked. |
| 2:45-3:00 | History | "Both sides approved identical terms, stock went down, receipts exist for both. The model proposed; people decided. Hindi and Telugu speech recognition is still experimental." |

If a spoken sentence is not understood, the app shows "I could not hear that clearly", puts the words in the box and focuses it. Show that once if it happens. Do not cut it out.
