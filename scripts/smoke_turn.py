"""Live smoke test against a running server: visitor price turns in three languages, speech, trace."""
import json
import sys
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8")
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
CASES = [
    ("en", "tomato price in Hyderabad today?"),
    ("hi", "हैदराबाद में टमाटर का भाव क्या है?"),
    ("te", "హైదరాబాద్ లో టమాటా ధర ఎంత ఉంది"),
    ("en", "I have 500 kg of tomatoes near Hyderabad, find the market price and help me sell them"),
    ("en", "hello"),
]
with httpx.Client(base_url=BASE, timeout=180) as c:
    for lang, text in CASES:
        t = time.time()
        r = c.post("/api/agent/turn", json={"text": text, "language": lang})
        dt = time.time() - t
        if r.status_code != 200:
            print("ERR", r.status_code, r.text[:300])
            continue
        j = r.json()
        print(f"\n[{lang}] {text}  ({dt:.1f}s) goal={j['goal']} planner={[(p['planner'], p['action'], p['ms']) for p in j['planner']]}")
        for rep in j["replies"]:
            print("  >", rep["template_id"], "|", rep["text"][:230])
        print("  trace:", [(x["tool"], x["status"], x["authz"], x["ms"]) for x in j["trace"]])
    first = j["replies"][0]["id"]
    s = c.post(f"/api/messages/{first}/speech")
    print("speech:", s.status_code, s.headers.get("content-type"), len(s.content), "bytes")
