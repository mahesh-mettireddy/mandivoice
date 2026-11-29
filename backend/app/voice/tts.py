"""Neural speech synthesis with Indic Tiny TTS (ONNX Runtime, CPU). One shared code snapshot, per-language model folders."""
from __future__ import annotations

import hashlib
import io
import sys
import threading
from collections import OrderedDict
from typing import Any

from ..config import settings
from ..i18n import languages


class TtsBusy(Exception):
    pass


class TtsUnavailable(Exception):
    pass


class TtsProvider:
    def __init__(self) -> None:
        self._models: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._run = threading.Semaphore(1)
        self._waiting = 0
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self.state: dict[str, str] = {}

    def _dir(self, lang: str):
        reg = {l["code"]: l for l in languages()}
        d = reg.get(lang, {}).get("tts_dir")
        return (settings.models_dir / "tts" / d) if d else None

    def available(self, lang: str) -> bool:
        d = self._dir(lang)
        return bool(d and (d / "onnx" / "vocoder.onnx").exists() and (d / "onnx" / "text_encoder.onnx").exists() and (d / "onnx" / "flow_decoder.onnx").exists())

    def _load(self, lang: str) -> Any:
        with self._lock:
            if lang in self._models:
                return self._models[lang]
            if not self.available(lang):
                self.state[lang] = "not_started"
                raise TtsUnavailable(lang)
            self.state[lang] = "loading"
            code_dir = str(settings.models_dir / "tts" / "english")
            if code_dir not in sys.path:
                sys.path.insert(0, code_dir)
            from indic_tiny_tts import TinyTTSOnnx  # type: ignore[import-not-found]

            m = TinyTTSOnnx.from_pretrained(str(self._dir(lang)))
            self._models[lang] = m
            self.state[lang] = "ready"
            return m

    def warm(self, lang: str) -> None:
        """Load the voice and run one short synthesis (not cached) so the first spoken reply is fast."""
        with self._run:
            m = self._load(lang)
            m.synthesize("OK", voice="female")

    def synthesize(self, speech_text: str, lang: str, voice: str = "female") -> bytes:
        key = hashlib.sha256(f"{lang}|{voice}|{speech_text}".encode()).hexdigest()
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if self._waiting >= 4:
            raise TtsBusy()
        self._waiting += 1
        try:
            with self._run:
                m = self._load(lang)
                wav = m.synthesize(speech_text, voice=voice)
        finally:
            self._waiting -= 1
        import soundfile as sf

        buf = io.BytesIO()
        sf.write(buf, wav, 24000, format="WAV", subtype="PCM_16")
        data = buf.getvalue()
        self._cache[key] = data
        while len(self._cache) > 64:
            self._cache.popitem(last=False)
        return data
