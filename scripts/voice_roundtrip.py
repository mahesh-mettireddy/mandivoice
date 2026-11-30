"""Synthetic voice round trip against a running app: TTS audio -> /api/voice/transcribe -> agent turn -> spoken reply.

This is NOT human validation. Synthetic speech is cleaner than a real microphone (R-LANG-02 still needs real speakers).
Usage: python scripts/voice_roundtrip.py [base_url] [language] [phrase]
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
LANG = sys.argv[2] if len(sys.argv) > 2 else "en"
DEFAULTS = {"en": "What is the tomato price in Hyderabad", "hi": "हैदराबाद में टमाटर का भाव क्या है", "te": "హైదరాబాద్ లో టమాటా ధర ఎంత"}
PHRASE = sys.argv[3] if len(sys.argv) > 3 else DEFAULTS.get(LANG, DEFAULTS["en"])


def main() -> None:
    c = httpx.Client(base_url=BASE, timeout=300)
    # 1. synthesize the phrase locally with the same TTS the app uses (needs backend deps and MODELS_DIR), at 16 kHz mono
    sys.path.insert(0, str(ROOT / "backend"))
    import io

    import numpy as np
    import soundfile as sf

    from app.voice.tts import TtsProvider

    wav24 = TtsProvider().synthesize(PHRASE, LANG)
    data, sr = sf.read(io.BytesIO(wav24), dtype="float32")
    data = np.interp(np.linspace(0, len(data) - 1, int(len(data) * 16000 / sr)), np.arange(len(data)), data).astype("float32")
    buf = io.BytesIO()
    sf.write(buf, data, 16000, format="WAV", subtype="PCM_16")
    wav = type("W", (), {"content": buf.getvalue()})
    print("audio", len(wav.content), "bytes", round(len(data) / 16000, 1), "s")
    t0 = time.time()
    tr = c.post("/api/voice/transcribe", files={"audio": ("speech.wav", wav.content, "audio/wav")}, data={"language": LANG})
    print("transcribe", tr.status_code, round(time.time() - t0, 1), "s")
    body = tr.json()
    print("heard:", body.get("text"), "| script_ok:", body.get("script_ok"), "| avg_logprob:", body.get("avg_logprob"))
    t0 = time.time()
    turn = c.post("/api/agent/turn", json={"text": body["text"], "language": LANG, "source": "voice", "conversation_id": None}).json()
    print("turn", round(time.time() - t0, 1), "s | planner:", [(p["planner"], p["action"]) for p in turn["planner"]], "| tools:", [t["tool"] for t in turn["trace"]])
    print("reply:", turn["replies"][0]["text"][:200])


if __name__ == "__main__":
    main()
