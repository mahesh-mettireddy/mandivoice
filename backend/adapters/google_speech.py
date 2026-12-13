"""Configured Google Speech-to-Text v2 and Text-to-Speech v1 over TLS."""

import asyncio
import base64
import importlib.util
import json
import logging
import math
import os
import re
from dataclasses import dataclass
from time import monotonic
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from adapters.audio_codec import recognition_wav
from intelligence.contracts import AudioInput, CanonicalSpeech, Locale, ProviderError, TranscriptResult
from intelligence.gateway import Gateway

LOG = logging.getLogger(__name__)
LOCALES: dict[Locale, str] = {"en": "en-IN", "hi": "hi-IN", "te": "te-IN"}
SCOPE = "https://www.googleapis.com/auth/cloud-platform"


class GoogleTransport(Protocol):
    async def post(self, url: str, body: dict[str, Any], deadline: float) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ADCTransport:
    project: str

    async def post(self, url: str, body: dict[str, Any], deadline: float) -> dict[str, Any]:
        def headers() -> dict[str, str]:
            import google.auth  # type: ignore[import-untyped]
            from google.auth.exceptions import GoogleAuthError  # type: ignore[import-untyped]
            from google.auth.transport.requests import Request  # type: ignore[import-untyped]

            transport = Request()

            def bounded(*args: Any, **kwargs: Any) -> Any:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ProviderError("TIMEOUT")
                kwargs["timeout"] = min(remaining, 5.0)
                return transport(*args, **kwargs)

            try:
                credentials, _ = google.auth.default(scopes=[SCOPE])
                values: dict[str, str] = {}
                credentials.before_request(bounded, "POST", url, values)
            except GoogleAuthError as exc:
                raise ProviderError("UNAVAILABLE") from exc
            return {**values, "x-goog-user-project": self.project}

        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ProviderError("TIMEOUT")
        try:
            async with asyncio.timeout(remaining):
                authorization = await asyncio.to_thread(headers)
                async with httpx.AsyncClient(follow_redirects=False, timeout=min(remaining, 10.0)) as client:
                    response = await client.post(url, headers=authorization, json=body)
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise ProviderError("TIMEOUT") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("UNAVAILABLE") from exc
        if response.status_code == 429:
            raise ProviderError("RATE_LIMIT")
        if not response.is_success:
            raise ProviderError("UNAVAILABLE")
        try:
            result = response.json()
            if not isinstance(result, dict):
                raise ProviderError("INVALID_SCHEMA")
            return result
        except ValueError as exc:
            raise ProviderError("INVALID_SCHEMA") from exc


@dataclass(frozen=True)
class GoogleSTT:
    project: str
    location: str
    model: str
    locales: frozenset[Locale]
    transport: GoogleTransport

    async def transcribe(self, audio: AudioInput, locale: Locale, deadline: float) -> TranscriptResult:
        if locale not in self.locales:
            raise ProviderError("UNAVAILABLE")
        wav = await recognition_wav(audio, deadline)
        host = (
            "speech.googleapis.com" if self.location == "global" else f"{self.location}-speech.googleapis.com"
        )
        path = f"projects/{quote(self.project, safe='')}/locations/{self.location}/recognizers/_:recognize"
        result = await self.transport.post(
            f"https://{host}/v2/{path}",
            {
                "config": {"autoDecodingConfig": {}, "languageCodes": [LOCALES[locale]], "model": self.model},
                "content": base64.b64encode(wav).decode("ascii"),
            },
            deadline,
        )
        try:
            chunks = []
            confidences = []
            languages = []
            for item in result.get("results", []):
                alternatives = item.get("alternatives", [])
                if not alternatives:
                    raise ProviderError("INVALID_INPUT")
                top = alternatives[0]
                chunks.append(top["transcript"])
                confidences.append(top.get("confidence"))
                languages.append(item.get("languageCode"))
            raw = " ".join(chunks)
        except (AttributeError, TypeError, KeyError) as exc:
            raise ProviderError("INVALID_SCHEMA") from exc
        if not raw.strip() or len(raw) > 4000:
            raise ProviderError("INVALID_INPUT")
        return TranscriptResult(
            text=raw.strip(),
            raw_text=raw,
            locale=languages[0] if all(lang == LOCALES[locale] for lang in languages) else None,
            provider="GOOGLE_STT_V2",
            model=self.model,
            mode="RECOGNIZED",
            segment_count=len(chunks),
            # Never average away a weak number or infer a missing score.
            confidence=min(map(float, confidences)) if all(
                type(score) in (int, float) and 0 <= score <= 1 and math.isfinite(score)
                for score in confidences
            ) else None,
        )


@dataclass(frozen=True)
class GoogleTTS:
    voices: dict[Locale, str]
    transport: GoogleTransport

    async def synthesize(self, text: CanonicalSpeech, locale: Locale, deadline: float) -> bytes:
        if locale not in self.voices:
            raise ProviderError("UNAVAILABLE")
        result = await self.transport.post(
            "https://texttospeech.googleapis.com/v1/text:synthesize",
            {
                "input": {"text": text.text},
                "voice": {"languageCode": LOCALES[locale], "name": self.voices[locale]},
                "audioConfig": {"audioEncoding": "MP3"},
            },
            deadline,
        )
        try:
            audio = base64.b64decode(result["audioContent"], validate=True)
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError("INVALID_SCHEMA") from exc
        if not 0 < len(audio) <= 1024 * 1024:
            raise ProviderError("INVALID_SCHEMA")
        return audio


def configure_voice(gateway: Gateway) -> None:
    """Enable each service only with explicit, owner-verified locale configuration."""
    stt = os.getenv("STT_PROVIDER") == "google"
    tts = os.getenv("TTS_PROVIDER") == "google"
    if not (stt or tts):
        return
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        LOG.warning("Google speech disabled: project is missing or invalid")
        return
    from shutil import which

    try:
        auth_installed = importlib.util.find_spec("google.auth") is not None
    except ModuleNotFoundError:
        auth_installed = False
    if not auth_installed:
        LOG.warning("Google speech disabled: install the voice dependency extra")
        return
    transport = ADCTransport(project)
    if stt:
        location = os.getenv("STT_LOCATION", "")
        model = os.getenv("STT_MODEL", "")
        tags = set(os.getenv("STT_LOCALES", "").split(","))
        supported = frozenset(tag for tag in LOCALES if tag in tags)
        if all(
            (
                re.fullmatch(r"[a-z0-9-]+", location),
                re.fullmatch(r"[a-z0-9_]+", model),
                supported and tags == supported,
                which("ffmpeg"),
                which("ffprobe"),
            )
        ):
            gateway.listeners = (GoogleSTT(project, location, model, supported, transport),)
        else:
            LOG.warning("Google STT disabled: configure the tested model, locales, region and codecs")
    if tts:
        try:
            raw = json.loads(os.getenv("TTS_VOICE", "{}"))
        except ValueError:
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        voices = {
            key: raw[key]
            for key in LOCALES
            if isinstance(raw.get(key), str) and raw[key].startswith(LOCALES[key] + "-")
        }
        if voices and raw == voices:
            gateway.speaker = GoogleTTS(voices, transport)
        else:
            LOG.warning("Google TTS disabled: configure a tested voice for each enabled locale")
