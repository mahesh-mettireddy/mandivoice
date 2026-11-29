"""Live acceptance run against a running server with the real model: two users, Telugu seller and Hindi buyer, text input.

Not a unit test: it exercises the real LLM planner, the live market provider and the whole marketplace (requirements §16).
"""
import sys
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8")
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
SUFFIX = str(int(time.time()))[-5:]


class U:
    def __init__(self, handle, lang):
        self.c = httpx.Client(base_url=BASE, timeout=240)
        self.lang, self.conv = lang, None
        r = self.c.post("/api/auth/register", json={"handle": f"{handle}{SUFFIX}", "display_name": handle.title(), "password": "a long password 1", "language": lang,
                                                    "state": "Telangana", "district": "Hyderabad"})
        r.raise_for_status()
        self.csrf = r.json()["csrf"]

    def say(self, text):
        t = time.time()
        r = self.c.post("/api/agent/turn", json={"text": text, "language": self.lang, "conversation_id": self.conv}, headers={"X-CSRF-Token": self.csrf})
        r.raise_for_status()
        j = r.json()
        self.conv = j["conversation_id"]
        print(f"\n[{self.lang}] {text}   ({time.time()-t:.0f}s)")
        print("   planner:", [(p["planner"], p["action"]) for p in j["planner"]], "| tools:", [(x["tool"], x["status"], x["authz"]) for x in j["trace"]])
        for rep in j["replies"]:
            print("   >", rep["template_id"], "|", rep["text"][:160].replace("\n", " "), "| cards:", [c["type"] for c in rep["cards"]])
        return j

    def approve(self, j, **extra):
        for rep in j["replies"]:
            for c in rep["cards"]:
                if c["type"] == "approval":
                    d = c["data"]
                    r = self.c.post(f"/api/approvals/{d['pending_id']}/decision", json={"decision": "approve", "args_hash": d["args_hash"], **extra}, headers={"X-CSRF-Token": self.csrf})
                    print("   APPROVE", d["tool"], "->", r.status_code, (r.json().get("status") or r.json().get("error")) if r.headers.get("content-type", "").startswith("application/json") else "")
                    return r
        print("   (no approval card in this turn)")
        return None


a = U("sellera", "te")
b = U("buyerb", "hi")
j = a.say("నా దగ్గర 500 కిలోల టమాటా ఉంది, హైదరాబాద్ లో ధర చెప్పి అమ్మడానికి సహాయం చేయండి")
j = a.say("కిలో 22 రూపాయలు")
a.approve(j, acknowledge_price_warning=True)
j = b.say("मुझे हैदराबाद के पास 500 किलो टमाटर चाहिए, कोई विक्रेता ढूंढो")
j = b.say("20 रुपये किलो पर प्रस्ताव दो")
b.approve(j)
j = a.say("21 रुपये किलो का जवाबी प्रस्ताव दो")
a.approve(j)
j = b.say("ठीक है, मैं यह प्रस्ताव स्वीकार करता हूँ")
b.approve(j)
inbox = a.c.get("/api/inbox").json()
tr = inbox["trades_awaiting_me"][0]
r = a.c.post(f"/api/trades/{tr['id']}/approve", json={"terms_hash": tr["terms_hash"], "share_contact": False}, headers={"X-CSRF-Token": a.csrf})
print("\nTRADE APPROVE (seller):", r.status_code, r.json().get("status"), "receipt", r.json().get("receipt_no"))
a.say("मेरे पुराने सौदे दिखाओ" if False else "show my completed deals")
b.say("मेरे पुराने सौदे दिखाओ")
