"""Shared wall-clock budgets, retry restrictions and candidate cooldowns."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from time import monotonic
from typing import Any, TypeVar

from intelligence.contracts import LanguageModelPort, ProviderError, SpeechToTextPort, TextToSpeechPort
from intelligence.telemetry import measure

T=TypeVar("T")
R=TypeVar("R")


@dataclass
class Gateway:
    models: Sequence[LanguageModelPort]=()
    listeners: Sequence[SpeechToTextPort]=()
    speaker: TextToSpeechPort|None=None
    agent: Any | None = None
    cooldown_until:dict[int,float]=field(default_factory=dict)
    turn_seconds:float=20
    model_seconds:float=12
    attempts:int=2

    async def call(self,providers:Sequence[T],invoke:Callable[[T],Awaitable[R]],deadline:float)->R:
        last=ProviderError("UNAVAILABLE")
        tries=0
        for provider in providers:
            if tries>=self.attempts:break
            if self.cooldown_until.get(id(provider),0)>monotonic():continue
            available=deadline-monotonic()
            if available<=0: raise ProviderError("TIMEOUT")
            tries+=1
            try:
                with measure(provider, fallback=tries>1):
                    return await asyncio.wait_for(invoke(provider),timeout=available)
            except TimeoutError:
                last=ProviderError("TIMEOUT")
            except ProviderError as exc:
                if exc.code not in {"UNAVAILABLE","TIMEOUT","RATE_LIMIT","INVALID_SCHEMA"}:
                    raise
                last=exc
            self.cooldown_until[id(provider)]=monotonic()+30
        raise last
