"""Direct human-like Gemini tool-calling agent with PostgreSQL conversational memory."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from starlette.concurrency import run_in_threadpool

from adapters import wishu_store as store
from adapters.access import Sql, engine
from adapters.google_speech import GoogleTransport
from intelligence.agent_tools import (
    AgentTurnEffects,
    agent_system_prompt,
    execute_agent_tool,
    tool_declarations,
)
from intelligence.contracts import Answer, Locale, ProviderError, Selection, Task
from intelligence.history import safe_visible
from intelligence.telemetry import usage
from shared.core import Principal


def _json_safe(value: Any) -> Any:
    """Convert dates, UUIDs, and Decimal-like values into JSON-serializable primitives."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (UUID, date, datetime)):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return json.loads(json.dumps(value, default=str))


def _clean_speech_text(raw: str) -> str:
    """Strip markdown markers so responses read naturally on screen and via TTS."""
    txt = (raw or "").strip()
    txt = re.sub(r"\*\*(.*?)\*\*", r"\1", txt)
    txt = re.sub(r"\*([^*\n]+)\*", r"\1", txt)
    txt = re.sub(r"__(.*?)__", r"\1", txt)
    txt = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", txt)
    txt = re.sub(r"(?m)^\s*[-*•]\s+", "", txt)
    txt = re.sub(r"`([^`]+)`", r"\1", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    cleaned = safe_visible(txt).strip()
    return cleaned[:1950] if cleaned else ""


def _load_ctx(p: Principal, ui_context: Selection | None, current_task: Task | None) -> dict[str, Any]:
    with engine.begin() as conn:
        u = Sql(conn)
        return store.load_agent_context(u, p, ui_context=ui_context, current_task=current_task)


def _save_memory(
    p: Principal,
    locale: Locale,
    channel: str,
    user_text: str,
    assistant_text: str,
    eff: AgentTurnEffects,
) -> None:
    with engine.begin() as conn:
        u = Sql(conn)
        store.record_memory(
            u,
            p,
            channel="HTTP" if channel != "LIVE" else "LIVE",
            speaker="USER",
            locale=locale,
            content=user_text,
            topic=eff.topic,
            tool_calls=eff.tool_log or None,
        )
        store.record_memory(
            u,
            p,
            channel="HTTP" if channel != "LIVE" else "LIVE",
            speaker="ASSISTANT",
            locale=locale,
            content=assistant_text,
            topic=eff.topic,
        )
        patch: dict[str, Any] = {"last_locale": locale}
        if eff.topic:
            patch["last_topic_crop"] = eff.topic
        if eff.task_ref:
            patch["last_task"] = f"{eff.task_ref.kind}:{eff.task_ref.id}@v{eff.task_ref.revision}"
        summary_line = None
        if eff.topic or eff.task_ref or eff.tool_log:
            tools_used = ", ".join(str(x.get("tool")) for x in eff.tool_log[-3:] if x.get("tool"))
            summary_line = (
                f"Active locale={locale}; topic={eff.topic or 'general'}; "
                f"task={eff.task_ref.kind if eff.task_ref else 'none'}; "
                f"recent_actions={tools_used or 'conversation'}."
            )
        store.update_memory_state(u, p, summary=summary_line, patch=patch)


@dataclass(frozen=True)
class GoogleAgent:
    project: str
    location: str
    model: str
    transport: GoogleTransport
    max_tool_rounds: int = 5
    api_mode: str = "vertex"
    max_output_tokens: int = 1024

    async def _generate(
        self,
        system_text: str,
        contents: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        deadline: float,
    ) -> list[dict[str, Any]]:
        if self.api_mode == "developer_api":
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        else:
            host = (
                "aiplatform.googleapis.com"
                if self.location == "global"
                else f"{self.location}-aiplatform.googleapis.com"
            )
            model = f"projects/{self.project}/locations/{self.location}/publishers/google/models/{self.model}"
            endpoint = f"https://{host}/v1/{model}:generateContent"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_text}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.35,
                "candidateCount": 1,
                "maxOutputTokens": self.max_output_tokens,
            },
        }
        if tools:
            body["tools"] = tools
            body["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}

        result = await self.transport.post(endpoint, body, deadline)
        try:
            usage(result.get("usageMetadata"))
            if result.get("promptFeedback", {}).get("blockReason"):
                raise ProviderError("REFUSAL")
            candidate = result["candidates"][0]
            reason = candidate.get("finishReason")
            if reason in {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "RECITATION", "SPII"}:
                raise ProviderError("REFUSAL")
            if reason not in {"STOP", None}:
                raise ProviderError("INVALID_SCHEMA")
            parts = candidate["content"]["parts"]
            if not isinstance(parts, list):
                raise ProviderError("INVALID_SCHEMA")
            return [part for part in parts if isinstance(part, dict)]
        except (IndexError, KeyError, TypeError, AttributeError) as exc:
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
        system_text = agent_system_prompt(context, locale, channel=channel)
        decls = tool_declarations(p.role)
        tools = [{"functionDeclarations": decls}] if decls else None
        contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": transcript}]}]
        eff = AgentTurnEffects(outcome="INFORMATION")
        reply_text = ""

        for round_idx in range(self.max_tool_rounds + 1):
            use_tools = tools if round_idx < self.max_tool_rounds else None
            parts = await self._generate(system_text, contents, use_tools, deadline)
            fn_calls = [part["functionCall"] for part in parts if part.get("functionCall")]
            if not fn_calls or round_idx >= self.max_tool_rounds:
                raw_reply = "".join(
                    part["text"]
                    for part in parts
                    if not part.get("thought", False) and isinstance(part.get("text"), str)
                )
                reply_text = _clean_speech_text(raw_reply)
                if reply_text:
                    break
                if eff.tool_log and round_idx < self.max_tool_rounds:
                    continue
                raise ProviderError("INVALID_SCHEMA")

            contents.append({"role": "model", "parts": parts})
            responses: list[dict[str, Any]] = []
            for fc in fn_calls:
                fname = str(fc.get("name") or "")
                fargs = dict(fc.get("args") or {})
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
                responses.append(
                    {
                        "functionResponse": {
                            "name": fname,
                            "response": _json_safe(tool_res),
                        }
                    }
                )
            contents.append({"role": "user", "parts": responses})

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
