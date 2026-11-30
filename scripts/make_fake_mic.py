"""Make the synthetic microphone file for the Playwright voice test (gitignored *.wav).

Usage (from repo root, MODELS_DIR pointing at the models folder):
  backend/.venv/Scripts/python.exe scripts/make_fake_mic.py frontend/tests/e2e/tomato_price_en.wav
Then: FAKE_MIC_WAV=<absolute path> npx playwright test   (from frontend/, with the app running)
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.voice.tts import TtsProvider

out = Path(sys.argv[1] if len(sys.argv) > 1 else "tomato_price_en.wav")
wav = TtsProvider().synthesize("What is the tomato price in Hyderabad", "en")
d, sr = sf.read(io.BytesIO(wav), dtype="float32")
d = np.interp(np.linspace(0, len(d) - 1, int(len(d) * 16000 / sr)), np.arange(len(d)), d).astype("float32")
d = np.concatenate([np.zeros(8000, "float32"), d, np.zeros(32000, "float32")])
sf.write(out, d, 16000, subtype="PCM_16")
print("wrote", out, round(len(d) / 16000, 1), "s")
