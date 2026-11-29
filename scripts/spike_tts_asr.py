"""S-04 + S-02 spike: synthesize with Indic Tiny TTS (ONNX), then transcribe with faster-whisper small and parse numbers.

NOTE: a TTS->ASR round trip is a pipeline check, not human-speech validation (R-LANG-04.5).
"""
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / ".models"
sys.path.insert(0, str(MODELS / "tts" / "english"))  # one shared code snapshot; model folders differ per language
sys.path.insert(0, str(ROOT / "backend"))

from indic_tiny_tts import TinyTTSOnnx  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

from app.domain.numbers import extract  # noqa: E402

LINES = {
    "english": ("en", "The tomato price in Hyderabad is twenty rupees per kilogram. You have five hundred kilograms of tomatoes."),
    "hindi": ("hi", "हैदराबाद में टमाटर का भाव बीस रुपये प्रति किलो है। आपके पास पाँच सौ किलो टमाटर हैं।"),
    "telugu": ("te", "హైదరాబాద్ లో టమాటా ధర కిలో ఇరవై రూపాయలు. మీ దగ్గర ఐదు వందల కిలోలు టమాటా ఉన్నాయి."),
}
DIGITS = {
    "english": "You have 500 kilograms of tomatoes at 22 rupees per kilogram.",
    "hindi": "आपके पास 500 किलो टमाटर हैं।",
    "telugu": "మీ దగ్గర 500 కిలోలు టమాటా ఉన్నాయి.",
}

out = ROOT / ".tmp"
out.mkdir(exist_ok=True)
asr = WhisperModel(str(MODELS / "asr" / "small"), device="cpu", compute_type="int8", cpu_threads=4)
for lang, (code, text) in LINES.items():
    t0 = time.time()
    tts = TinyTTSOnnx.from_pretrained(str(MODELS / "tts" / lang))
    load = time.time() - t0
    for tag, sentence in (("words", text), ("digits", DIGITS[lang])):
        t1 = time.time()
        wav = tts.synthesize(sentence, voice="female")
        syn = time.time() - t1
        path = out / f"{lang}_{tag}.wav"
        tts.save_wav(wav, str(path))
        dur = len(wav) / 24000
        t2 = time.time()
        segs, info = asr.transcribe(str(path), language=code, beam_size=1, vad_filter=False)
        text_out = " ".join(s.text.strip() for s in segs)
        asr_t = time.time() - t2
        ms = [(str(m.value), m.role, m.unit) for m in extract(text_out)]
        print(f"[{lang}/{tag}] load={load:.1f}s synth={syn:.2f}s audio={dur:.1f}s rtf={syn/dur:.2f} asr={asr_t:.1f}s", flush=True)
        print(f"   in : {sentence}\n   asr: {text_out}\n   num: {ms}", flush=True)
