"""Optional local Ollama agent sharing Wishu's safe tool registry and PostgreSQL memory."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from time import monotonic
from typing import Any

import httpx
from starlette.concurrency import run_in_threadpool

from adapters.google_agent import _clean_speech_text, _json_safe, _load_ctx, _save_memory
from intelligence.agent_tools import (
    AgentTurnEffects,
    agent_system_prompt,
    execute_agent_tool,
    tool_declarations,
)
from intelligence.contracts import Answer, Locale, ProviderError, Selection, Task
from shared.core import Principal


def _ollama_tools(role: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": decl["name"],
                "description": decl.get("description", ""),
                "parameters": decl.get("parameters", {"type": "object", "properties": {}}),
            },
        }
        for decl in tool_declarations(role)
    ]


@dataclass(frozen=True)
class OllamaAgent:
    base_url: str
    model: str
    max_output_tokens: int = 1024
    max_tool_rounds: int = 5

    async def _chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        deadline: float,
    ) -> dict[str, Any]:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ProviderError("TIMEOUT")
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0.3, "num_predict": self.max_output_tokens},
        }
        if tools:
            body["tools"] = tools
        try:
            async with asyncio.timeout(remaining):
                async with httpx.AsyncClient(follow_redirects=False, timeout=min(remaining, 15.0)) as client:
                    response = await client.post(f"{self.base_url}/api/chat", json=body)
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise ProviderError("TIMEOUT") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("UNAVAILABLE") from exc
        if response.status_code == 404:
            raise ProviderError("MODEL_UNAVAILABLE")
        if not response.is_success:
            raise ProviderError("UNAVAILABLE")
        try:
            data = response.json()
            msg = data["message"]
            if not isinstance(msg, dict):
                raise ProviderError("INVALID_SCHEMA")
            return msg
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("INVALID_SCHEMA") from exc

    async def respond(
        self,
        p: Principal,
        locale: Locale,
        transcript: str,
        *,
        channel: str = "HTTP",
        ui_context: Selection | None = None,
        current_task: Task | None = None,
        deadline: float,
    ) -> Answer:
        context = await run_in_threadpool(_load_ctx, p, ui_context, current_task)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": agent_system_prompt(context, locale, channel=channel)},
            {"role": "user", "content": transcript},
        ]
        tools = _ollama_tools(p.role)
        eff = AgentTurnEffects(outcome="INFORMATION")
        reply_text = ""

        for round_idx in range(self.max_tool_rounds + 1):
            use_tools = tools if round_idx < self.max_tool_rounds else None
            msg = await self._chat(messages, use_tools, deadline)
            calls = msg.get("tool_calls") or []
            if not calls or round_idx >= self.max_tool_rounds:
                reply_text = _clean_speech_text(str(msg.get("content") or ""))
                if reply_text:
                    break
                if eff.tool_log and round_idx < self.max_tool_rounds:
                    continue
                raise ProviderError("INVALID_SCHEMA")

            messages.append(msg)
            for tc in calls:
                fn = tc.get("function") or {}
                fname = str(fn.get("name") or "")
                raw_args = fn.get("arguments") or {}
                if isinstance(raw_args, str):
                    try:
                        fargs = dict(json.loads(raw_args))
                    except ValueError:
                        fargs = {}
                else:
                    fargs = dict(raw_args)
                tool_res = await execute_agent_tool(
                    fname,
                    fargs,
                    p,
                    locale,
                    ui_context=ui_context,
                    current_task=current_task,
                    effects=eff,
                )
                if eff.task_ref is not None:
                    current_task = eff.task_ref
                messages.append({"role": "tool", "content": json.dumps(_json_safe(tool_res))})

        if not reply_text:
            raise ProviderError("INVALID_SCHEMA")
        await run_in_threadpool(_save_memory, p, locale, channel, transcript, reply_text, eff)
        return Answer(
            outcome=eff.outcome,
            text=reply_text,
            task_ref=eff.task_ref,
            cards=eff.cards,
            proposal_id=eff.proposal_id,
        )
