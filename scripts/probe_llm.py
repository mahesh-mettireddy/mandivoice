"""Break planner calls into prompt reading and answer generation, against a running llama-server.

Run inside the app container: docker compose exec app python /tmp/probe_llm.py [rounds] [json|compact] [base_url]
`json` is the shipped request shape (JSON-schema answer). `compact` asks for "goal action" through a GBNF grammar,
with the same system prompt and examples written in that form. The first call per format warms its prompt cache and is not counted.
"""
from __future__ import annotations

import json
import statistics
import sys
import time

import httpx

sys.path.insert(0, "/app")
sys.path.insert(0, "backend")
from app.agent import planner  # noqa: E402
from app.config import settings  # noqa: E402

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 2
MODE = sys.argv[2] if len(sys.argv) > 2 else "json"
BASE = sys.argv[3] if len(sys.argv) > 3 else settings.llm_base_url
PHRASES = ["tomato price in Hyderabad", "I want to sell 500 kg of onions", "offer 20 rupees per kilo", "show my completed deals"]
ALLOWED = [a.strip() for a in (planner.BASE + ", ask, respond").split(",")]


def grammar(allowed: list[str]) -> str:
    alt = lambda xs: " | ".join(f'"{x}"' for x in xs)  # noqa: E731
    return f"root ::= goal \" \" action\ngoal ::= {alt(planner.GOALS)}\naction ::= {alt(allowed)}\n"


def body(text: str) -> dict:
    msgs = [{"role": "system", "content": planner.SYSTEM}]
    for u, a in planner.SHOTS:
        ans = json.dumps(a) if MODE == "json" else f"{a['goal']} {a['action']}"
        msgs += [{"role": "user", "content": u}, {"role": "assistant", "content": ans}]
    msgs.append({"role": "user", "content": planner.facts_line(text, True, False, False, [], ALLOWED)})
    b = {"messages": msgs, "temperature": 0, "max_tokens": 40, "cache_prompt": True}
    if MODE == "json":
        b["response_format"] = {"type": "json_schema", "json_schema": {"name": "plan", "strict": True, "schema": planner.schema_for(ALLOWED)}}
    else:
        b["grammar"] = grammar(ALLOWED)
    return b


def call(text: str) -> tuple[float, dict, str]:
    t = time.time()
    j = httpx.post(BASE + "/v1/chat/completions", json=body(text), timeout=400).json()
    return time.time() - t, j.get("timings", {}), j["choices"][0]["message"]["content"]


w, tm, out = call("warm up")
print(f"[{MODE}] warm-up {w:.1f}s (read {tm.get('prompt_n')} tok in {tm.get('prompt_ms', 0):.0f} ms)", flush=True)
rows = []
for _ in range(ROUNDS):
    for text in PHRASES:
        w, tm, out = call(text)
        rows.append((w, tm))
        print(f"[{MODE}] {w:5.2f}s  read {tm.get('prompt_n')} tok {tm.get('prompt_ms', 0):6.0f} ms (cached {tm.get('cache_n')})  "
              f"wrote {tm.get('predicted_n')} tok {tm.get('predicted_ms', 0):6.0f} ms  -> {out}", flush=True)
walls = [x for x, _ in rows]
print(f"[{MODE}] median {statistics.median(walls):.2f}s (min {min(walls):.2f}, max {max(walls):.2f}) | read median "
      f"{statistics.median(t.get('prompt_ms', 0) for _, t in rows):.0f} ms | write median {statistics.median(t.get('predicted_ms', 0) for _, t in rows):.0f} ms "
      f"| answer tokens {statistics.median(t.get('predicted_n', 0) for _, t in rows)}", flush=True)
