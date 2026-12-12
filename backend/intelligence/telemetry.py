"""Request-scoped, bounded provider observations. No user text or exception messages."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic
from typing import Iterator

from intelligence.contracts import ProviderError


@dataclass
class Attempt:
    provider: str
    fallback: int
    duration_ms: int = 0
    error: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None


attempts: ContextVar[list[Attempt] | None] = ContextVar("provider_attempts", default=None)
_current: ContextVar[Attempt | None] = ContextVar("active_provider", default=None)
_NAMES = {"GoogleGemini":"GEMINI", "GoogleSTT":"GOOGLE_STT_V2", "GoogleTTS":"GOOGLE_TTS",
          "AgmarknetOfficial":"AGMARKNET"}


def usage(data: object) -> None:
    item = _current.get()
    if item and isinstance(data, dict):
        for key, attr in (("promptTokenCount","tokens_in"),("candidatesTokenCount","tokens_out")):
            n = data.get(key)
            if type(n) is int and 0 <= n < 2**31:
                setattr(item,attr,n)


@contextmanager
def measure(provider: object, *, fallback: bool = False) -> Iterator[None]:
    events = attempts.get()
    metric = Attempt(_NAMES.get(type(provider).__name__, "OTHER"), int(fallback))
    token = _current.set(metric)
    start = monotonic()
    try:
        yield
    except ProviderError as exc:
        metric.error = exc.code if exc.code in {
            "UNAVAILABLE","TIMEOUT","INVALID_SCHEMA","RATE_LIMIT","REFUSAL","INVALID_INPUT"
        } else "OTHER"
        raise
    except TimeoutError:
        metric.error = "TIMEOUT"
        raise
    except BaseException:
        metric.error = "UNAVAILABLE"
        raise
    finally:
        _current.reset(token)
        metric.duration_ms = min(2**31-1, int(1000*(monotonic()-start)))
        if events is not None and len(events)<8:
            events.append(metric)
