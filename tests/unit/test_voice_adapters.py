"""Local codec and Google contract checks. The provider boundary is a test double."""

import asyncio
import base64
import io
import shutil
import subprocess
import wave
from time import monotonic
from typing import Any

import pytest

from adapters.audio_codec import CONFIRMATION_BYTES, recognition_wav
from adapters.google_speech import GoogleSTT, GoogleTTS, configure_voice
from intelligence.contracts import AudioInput, CanonicalSpeech, ProviderError
from intelligence.gateway import Gateway


def wav(seconds: int = 1) -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        file.writeframes(b"\0\0" * 8000 * seconds)
    return stream.getvalue()


class Stub:
    def __init__(self, result: dict[str, Any]):
        self.result = result
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def post(self, url: str, body: dict[str, Any], deadline: float) -> dict[str, Any]:
        self.calls.append((url, body))
        return self.result


@pytest.mark.asyncio
async def test_webm_opus_validation_and_recognition_derivative() -> None:
    assert shutil.which("ffmpeg") and shutil.which("ffprobe")
    completed = await asyncio.to_thread(
        subprocess.run,
        ["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", "-c:a", "libopus", "-f", "webm", "pipe:1"],
        input=wav(),
        capture_output=True,
        check=True,
    )
    original = completed.stdout
    capture = AudioInput(data=original, mime="audio/webm")
    normalized = await recognition_wav(capture, monotonic() + 5)
    with wave.open(io.BytesIO(normalized)) as file:
        assert file.getframerate() == 16000
        assert file.getnchannels() == 1
        assert file.getnframes() == 16000
    assert capture.data == original


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data,mime,confirmation",
    [
        (b"invalid bytes", "audio/webm", False),
        (wav(), "audio/ogg", False),
        (wav(31), "audio/wav", False),
        (wav(11), "audio/wav", True),
        (b"x" * (CONFIRMATION_BYTES + 1), "audio/wav", True),
    ],
)
async def test_invalid_and_over_limit_audio_is_rejected(data: bytes, mime: str, confirmation: bool) -> None:
    with pytest.raises(ProviderError) as error:
        await recognition_wav(AudioInput(data=data, mime=mime), monotonic() + 5, confirmation=confirmation)
    assert error.value.code == "INVALID_INPUT"


@pytest.mark.asyncio
async def test_google_stt_request_and_original_transcript() -> None:
    transport = Stub({"results": [{"alternatives": [{"transcript": "  టమాటా  "}]}]})
    speech = GoogleSTT("fake-project", "global", "verified_model_test", frozenset({"te"}), transport)
    result = await speech.transcribe(AudioInput(data=wav(), mime="audio/wav"), "te", monotonic() + 5)
    assert result.text == "టమాటా"
    assert result.raw_text == "  టమాటా  "
    assert result.confidence is None
    url, request = transport.calls[0]
    assert (
        url
        == "https://speech.googleapis.com/v2/projects/fake-project/locations/global/recognizers/_:recognize"
    )
    assert request["config"] == {
        "autoDecodingConfig": {},
        "languageCodes": ["te-IN"],
        "model": "verified_model_test",
    }
    assert base64.b64decode(request["content"]).startswith(b"RIFF")
    with pytest.raises(ProviderError, match="UNAVAILABLE"):
        await speech.transcribe(AudioInput(data=wav(), mime="audio/wav"), "hi", monotonic() + 5)
    assert len(transport.calls) == 1


@pytest.mark.asyncio
async def test_google_tts_exact_input_and_invalid_response() -> None:
    transport = Stub({"audioContent": base64.b64encode(b"test-only-mp3").decode()})
    tts = GoogleTTS({"hi": "hi-IN-Test"}, transport)
    text = CanonicalSpeech(text="तीस किलो")
    assert await tts.synthesize(text, "hi", monotonic() + 5) == b"test-only-mp3"
    assert transport.calls[0] == (
        "https://texttospeech.googleapis.com/v1/text:synthesize",
        {
            "input": {"text": text.text},
            "voice": {"languageCode": "hi-IN", "name": "hi-IN-Test"},
            "audioConfig": {"audioEncoding": "MP3"},
        },
    )
    transport.result = {"audioContent": "-invalid-"}
    with pytest.raises(ProviderError, match="INVALID_SCHEMA"):
        await tts.synthesize(text, "hi", monotonic() + 5)


def test_unconfigured_services_are_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STT_PROVIDER", raising=False)
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    gateway = Gateway()
    configure_voice(gateway)
    assert not gateway.listeners and gateway.speaker is None


@pytest.mark.asyncio
@pytest.mark.parametrize("second,expected", [(.94, .94), (.31, .31), (None, None), (True, None)])
async def test_segment_confidence(second, expected):
    transport = Stub({"results": [
        {"languageCode": "en-IN", "alternatives": [{"transcript": text, "confidence": score}]}
        for text, score in [("Hi Wishu", .98), ("sell tomatoes", second)]
    ]})
    speech = GoogleSTT("fake-project", "global", "verified_model_test", frozenset({"en"}), transport)
    result = await speech.transcribe(AudioInput(data=wav(), mime="audio/wav"), "en", monotonic()+5)
    assert result.locale == "en-IN" and result.text == "Hi Wishu sell tomatoes"
    assert result.confidence == expected
    assert result.segment_count == 2
