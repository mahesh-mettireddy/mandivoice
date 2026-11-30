"""Compare ASR models on synthetic speech (TTS -> ASR). NOT human validation: synthetic voices are cleaner than microphones.

Usage (repo root, MODELS_DIR set, app not running to free RAM):
  backend/.venv/Scripts/python.exe scripts/asr_compare.py small turbo
Prints, per language and phrase: model, seconds, similarity to the intended phrase, usable flag, transcript.
"""
from __future__ import annotations

import difflib
import io
import os
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("MODELS_DIR", str(ROOT / ".models"))
sys.stdout.reconfigure(encoding="utf-8")

from app.voice.asr import AsrProvider  # noqa: E402
from app.voice.tts import TtsProvider  # noqa: E402

PHRASES = {
    "en": ["What is the tomato price in Hyderabad", "I want to sell 500 kg of onions", "Make an offer at 20 rupees per kilo"],
    "hi": ["हैदराबाद में टमाटर का भाव क्या है", "मुझे 500 किलो प्याज़ बेचना है", "आलू का भाव बताओ गुंटूर में", "20 रुपये किलो पर प्रस्ताव दो"],
    "te": ["హైదరాబాద్ లో టమాటా ధర ఎంత", "నా దగ్గర 500 కిలోల టమాటా ఉంది", "ఉల్లిపాయ రేటు చెప్పండి", "కిలో 22 రూపాయలు"],
}


def to_wav16(wav24: bytes) -> bytes:
    d, sr = sf.read(io.BytesIO(wav24), dtype="float32")
    d = np.interp(np.linspace(0, len(d) - 1, int(len(d) * 16000 / sr)), np.arange(len(d)), d).astype("float32")
    b = io.BytesIO()
    sf.write(b, d, 16000, format="WAV", subtype="PCM_16")
    return b.getvalue()


def main() -> None:
    models = sys.argv[1:] or ["small"]
    tts = TtsProvider()
    clips = {(lg, p): to_wav16(tts.synthesize(p, lg)) for lg, ps in PHRASES.items() for p in ps}
    for name in models:
        asr = AsrProvider(name)
        t0 = time.time()
        asr.load()
        print(f"== model {name}: load {time.time() - t0:.1f}s", flush=True)
        for (lg, p), wav in clips.items():
            t = time.time()
            try:
                r = asr.transcribe(wav, lg, max_seconds=30)
            except Exception as e:  # noqa: BLE001
                print(f"{name} {lg} ERR {type(e).__name__} {p}", flush=True)
                continue
            sim = difflib.SequenceMatcher(None, p.casefold().replace("?", ""), r["text"].casefold().replace("?", "")).ratio()
            print(f"{name} {lg} {time.time() - t:5.1f}s sim={sim:.2f} usable={r['usable']} | want: {p} | got: {r['text']}", flush=True)


if __name__ == "__main__":
    main()
