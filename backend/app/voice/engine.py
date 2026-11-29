"""Process-wide voice engines (one ASR, one TTS) shared by routes."""
from .asr import AsrProvider
from .tts import TtsProvider

asr = AsrProvider()
tts = TtsProvider()
