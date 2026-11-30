"""Speech recognition with faster-whisper (CPU, INT8). Audio is decoded in memory and never written to disk (R-VOICE-06)."""
from __future__ import annotations

import io
import threading
import time
from pathlib import Path
from typing import Any

from ..config import constrained_memory, settings
from .quality import assess, clean_for_edit

# Unicode ranges used for the script check (R-VOICE-02.4)
SCRIPT_RANGES = {"en": [(0x41, 0x24F)], "hi": [(0x900, 0x97F)], "te": [(0xC00, 0xC7F)]}

DOMAIN_PROMPT = {
    "en": "Tomato, onion, potato, kilogram, quintal, rupees per kilo, Hyderabad, Guntur.",
    "hi": "टमाटर, प्याज, आलू, किलो, क्विंटल, रुपये प्रति किलो, हैदराबाद।",
    "te": "టమాటా, ఉల్లిపాయ, బంగాళాదుంప, కిలో, క్వింటాల్, రూపాయలు, హైదరాబాద్.",
}


class AsrBusy(Exception):
    pass


class AsrBadAudio(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def script_ok(text: str, lang: str, threshold: float = 0.6) -> bool:
    ranges = SCRIPT_RANGES.get(lang)
    letters = [ch for ch in text if ch.isalpha()]
    if not ranges or not letters:
        return bool(letters) if not ranges else False
    hit = sum(1 for ch in letters if any(a <= ord(ch) <= b for a, b in ranges))
    return hit / len(letters) >= threshold


_RUN = threading.Semaphore(1)  # one recognition at a time across all models: they share the same CPU cores


def available_mb() -> int:
    """Memory the kernel could give a new process, in MB (reclaimable cache counts). Large on machines without /proc."""
    try:
        with open("/proc/meminfo", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 1 << 30


class AsrProvider:
    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or settings.asr_model
        self._model: Any = None
        self._load_lock = threading.Lock()
        self._run = _RUN
        self._waiting = 0
        self._waiting_lock = threading.Lock()
        self.state = "not_started"
        self.error: str | None = None

    @property
    def model_dir(self) -> Path:
        return settings.models_dir / "asr" / self.model_name

    def available(self) -> bool:
        return (self.model_dir / "model.bin").exists()

    def unload(self) -> None:
        """Drop the loaded model (it reloads on the next use). Used on small machines after each Hindi or Telugu request."""
        import gc

        with self._load_lock:
            self._model = None
            self.state = "idle"
        gc.collect()

    def load(self) -> None:
        with self._load_lock:
            if self._model is not None:
                return
            self.state = "loading"
            try:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(str(self.model_dir), device="cpu", compute_type="int8", cpu_threads=settings.asr_threads)
                self.state = "ready"
            except Exception as e:
                self.state, self.error = "failed", f"{type(e).__name__}: {e}"[:200]
                raise

    def warm(self) -> None:
        """Run one tiny decode so the first real request does not pay graph and thread start-up cost."""
        import numpy as np

        self.load()
        segs, _ = self._model.transcribe(np.zeros(16000, dtype="float32"), language="en", beam_size=1, vad_filter=False, max_new_tokens=4)
        list(segs)

    def transcribe(self, audio: bytes, lang: str, *, max_seconds: int) -> dict[str, Any]:
        with self._waiting_lock:
            if self._waiting >= 4:
                raise AsrBusy()
            self._waiting += 1
        try:
            with self._run:
                return self._do(audio, lang, max_seconds)
        finally:
            with self._waiting_lock:
                self._waiting -= 1

    def _do(self, audio: bytes, lang: str, max_seconds: int) -> dict[str, Any]:
        if self._model is None:
            self.load()
        from faster_whisper.audio import decode_audio

        try:
            samples = decode_audio(io.BytesIO(audio), sampling_rate=16000)
        except Exception as e:
            raise AsrBadAudio("AUDIO_DECODE_FAILED") from e
        dur = len(samples) / 16000
        if dur < 0.3:
            raise AsrBadAudio("AUDIO_TOO_SHORT")
        if dur > max_seconds + 0.5:
            raise AsrBadAudio("AUDIO_TOO_LONG")
        t0 = time.time()
        segs, _info = self._model.transcribe(
            samples, language=lang, beam_size=1, temperature=0.0, vad_filter=True, condition_on_previous_text=False,
            initial_prompt=DOMAIN_PROMPT.get(lang), max_new_tokens=120, no_speech_threshold=0.6)
        parts, lps = [], []
        for s in segs:
            parts.append(s.text.strip())
            lps.append(s.avg_logprob)
        text = " ".join(p for p in parts if p).strip()
        avg = sum(lps) / len(lps) if lps else -9.0
        reason = assess(text, dur)
        shown = clean_for_edit(text) if reason else text
        return {"text": shown, "language": lang, "avg_logprob": round(avg, 3), "duration": round(dur, 2),
                "script_ok": script_ok(shown, lang), "usable": reason is None, "unusable_reason": reason,
                "asr_ms": int((time.time() - t0) * 1000), "model": self.model_name}

def parse_routes(spec: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (spec or "").split(","):
        if "=" in part:
            lang, model = part.split("=", 1)
            if lang.strip() and model.strip():
                out[lang.strip()] = model.strip()
    return out


class AsrRouter:
    """Picks the recognizer for a language. English uses the fast small model. Hindi and Telugu use a larger one, because the
    small model returned wrong numbers (Hindi) or looping garbage (Telugu) on the same audio. If the larger model is not
    on disk yet, the small one answers and the transcript quality guard decides whether it is usable."""

    def __init__(self) -> None:
        self.default = AsrProvider(settings.asr_model)
        self.routes = parse_routes(settings.asr_routes)
        self._extra: dict[str, AsrProvider] = {}

    def provider_for(self, lang: str) -> AsrProvider:
        name = self.routes.get(lang)
        if not name or name == self.default.model_name:
            return self.default
        if name not in self._extra:
            self._extra[name] = AsrProvider(name)
        p = self._extra[name]
        return p if p.available() else self.default

    def named(self, name: str) -> AsrProvider:
        if name == self.default.model_name:
            return self.default
        if name not in self._extra:
            self._extra[name] = AsrProvider(name)
        return self._extra[name]

    def extras(self) -> list[AsrProvider]:
        for name in set(self.routes.values()):
            if name != self.default.model_name and name not in self._extra:
                self._extra[name] = AsrProvider(name)
        return list(self._extra.values())

    def state_for(self, lang: str) -> str:
        """State of the model that would serve this language right now."""
        name = self.routes.get(lang)
        p = self._extra.get(name) if name and name != self.default.model_name else self.default
        if p is None and name:
            p = AsrProvider(name)
            self._extra[name] = p
        p = p or self.default
        if p.state == "idle" or (p is not self.default and p.state == "not_started" and p.available() and constrained_memory()):
            return "ready"  # loaded on demand and released after each use
        if p.state == "not_started":
            return "not_started" if p.available() else "missing"
        return p.state

    # the default model answers readiness and the generic fields
    @property
    def state(self) -> str:
        return self.default.state

    @property
    def error(self) -> str | None:
        return self.default.error

    @property
    def model_name(self) -> str:
        return self.default.model_name

    def available(self) -> bool:
        return self.default.available()

    def load(self) -> None:
        self.default.load()

    def warm(self) -> None:
        self.default.warm()

    def transcribe(self, audio: bytes, lang: str, *, max_seconds: int) -> dict[str, Any]:
        p = self.provider_for(lang)
        small = p is not self.default and constrained_memory()
        if small:
            # On a small machine the language model, the voices and two recognizers do not fit together (ADR-022).
            # Release the small recognizer, and only load the large one if the memory is really there.
            self.default.unload()
            if available_mb() < settings.asr_large_min_free_mb and p._model is None:
                p, small = self.default, False
        try:
            return p.transcribe(audio, lang, max_seconds=max_seconds)
        finally:
            if small:
                p.unload()  # give the memory back before the planner runs
