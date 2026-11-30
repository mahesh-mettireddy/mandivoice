"""Time agent turns against a running app and print what the planner and cache did. Typed input, visitor session.

Usage: python scripts/latency_probe.py [base_url] [rounds]
"""
from __future__ import annotations

import statistics
import sys
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
PHRASES = ["tomato price in Hyderabad", "onion price in Guntur", "what is the price of potato in Warangal"]

c = httpx.Client(base_url=BASE, timeout=180)
wall: list[float] = []
for i in range(ROUNDS):
    for ph in PHRASES:
        t = time.time()
        r = c.post("/api/agent/turn", json={"text": ph, "language": "en", "source": "text"})
        dt = time.time() - t
        j = r.json()
        steps = [(p["planner"], p["ms"], p.get("prompt_n"), p.get("cache_n")) for p in j.get("planner", [])]
        wall.append(dt)
        print(f"{dt:5.1f}s {r.status_code} {ph!r} planner={steps} tools={[x['tool'] for x in j.get('trace', [])]}")
print(f"turns={len(wall)} median={statistics.median(wall):.1f}s max={max(wall):.1f}s min={min(wall):.1f}s")
