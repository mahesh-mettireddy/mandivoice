"""Process-wide voice engines (one ASR router, one TTS) shared by routes."""
from .asr import AsrRouter
from .tts import TtsProvider

asr = AsrRouter()
tts = TtsProvider()
