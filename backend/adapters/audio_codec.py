"""Validate captured containers and decode bounded audio without altering the original."""

import asyncio
import io
import json
import wave
from asyncio.subprocess import PIPE, Process
from time import monotonic

from intelligence.contracts import AudioInput, ProviderError

ORDINARY_BYTES = 5 * 1024 * 1024
CONFIRMATION_BYTES = 1024 * 1024
SAMPLE_RATE = 16000
FORMATS = {
    "audio/webm": ("webm", frozenset({"opus", "vorbis"})),
    "audio/ogg": ("ogg", frozenset({"opus", "vorbis"})),
    "audio/mp4": ("mp4", frozenset({"aac", "opus"})),
    "audio/mpeg": ("mp3", frozenset({"mp3"})),
    "audio/wav": ("wav", frozenset({"pcm_s16le", "pcm_s24le", "pcm_f32le"})),
}


async def _run(command: list[str], data: bytes, deadline: float) -> bytes:
    process: Process | None = None
    try:
        remaining = min(5.0, deadline - monotonic())
        if remaining <= 0:
            raise ProviderError("TIMEOUT")
        async with asyncio.timeout(remaining):
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=PIPE,
                stdout=PIPE,
                stderr=PIPE,
            )
            output, error = await process.communicate(data)
        if process.returncode or error:
            raise ProviderError("INVALID_INPUT")
        return output
    except TimeoutError as exc:
        raise ProviderError("TIMEOUT") from exc
    except FileNotFoundError as exc:
        raise ProviderError("UNAVAILABLE") from exc
    finally:
        if process is not None and process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


async def recognition_wav(
    audio: AudioInput,
    deadline: float,
    *,
    confirmation: bool = False,
) -> bytes:
    """Return a bounded derivative for STT. Evidence capture retains AudioInput.data."""
    seconds = 10 if confirmation else 30
    max_bytes = CONFIRMATION_BYTES if confirmation else ORDINARY_BYTES
    spec = FORMATS.get(audio.mime)
    if spec is None or not 0 < len(audio.data) <= max_bytes:
        raise ProviderError("INVALID_INPUT")
    container, codecs = spec
    # Explicit demuxer and pipe-only access prevent playlist or URL interpretation.
    protocol = ["-protocol_whitelist", "pipe", "-f", container, "-i", "pipe:0"]
    raw_metadata = await _run(
        ["ffprobe", "-v", "error", *protocol, "-show_entries", "stream=codec_name,codec_type", "-of", "json"],
        audio.data,
        deadline,
    )
    try:
        streams = json.loads(raw_metadata)["streams"]
        if len(streams) != 1 or streams[0]["codec_type"] != "audio" or streams[0]["codec_name"] not in codecs:
            raise ProviderError("INVALID_INPUT")
    except (ValueError, KeyError, TypeError) as exc:
        raise ProviderError("INVALID_INPUT") from exc
    pcm = await _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-err_detect",
            "explode",
            *protocol,
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-t",
            str(seconds + 0.25),
            "-c:a",
            "pcm_s16le",
            "-f",
            "s16le",
            "pipe:1",
        ],
        audio.data,
        deadline,
    )
    if not 0 < len(pcm) <= seconds * SAMPLE_RATE * 2:
        raise ProviderError("INVALID_INPUT")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return output.getvalue()
