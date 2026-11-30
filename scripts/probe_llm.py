"""Measure the planner prompt against a running llama-server: prompt tokens, cache hits and time per call.

Run inside the app container: docker compose exec app python /app/scripts/probe_llm.py
Or natively with LLM_BASE_URL set. It sends the same request shape as agent/planner.py.
"""
from __future__ import annotations

import json
import sys
import time

import httpx

sys.path.insert(0, "/app")
sys.path.insert(0, "backend")
from app.agent import planner  # noqa: E402
from app.config import settings  # noqa: E402


def body(text: str, allowed: list[str]) -> dict:
    msgs = [{"role": "system", "content": planner.SYSTEM}]
    for u, a in planner.SHOTS:
        msgs += [{"role": "user", "content": u}, {"role": "assistant", "content": json.dumps(a)}]
    msgs.append({"role": "user", "content": planner.facts_line(text, True, False, False, [], allowed)})
    return {"messages": msgs, "temperature": 0, "max_tokens": 40, "cache_prompt": True,
            "response_format": {"type": "json_schema", "json_schema": {"name": "plan", "strict": True, "schema": planner.schema_for(allowed)}}}


for i, (text, slot) in enumerate([("tomato price in Hyderabad", None), ("onion price in Guntur", None), ("tomato price in Hyderabad", 0), ("tomato price in Hyderabad", 1)]):
    b = body(text, ["get_market_prices", "ask", "respond"])
    if slot is not None:
        b["id_slot"] = slot
    t = time.time()
    r = httpx.post(settings.llm_base_url + "/v1/chat/completions", json=b, timeout=300)
    j = r.json()
    tm = j.get("timings", {})
    print(f"call {i} slot={slot} {time.time() - t:5.1f}s prompt_tokens={j['usage']['prompt_tokens']} cache_n={tm.get('cache_n')} prompt_n={tm.get('prompt_n')} "
          f"prompt_ms={tm.get('prompt_ms')} predicted_ms={tm.get('predicted_ms')}")
