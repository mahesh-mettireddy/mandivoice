"""Launch against local PostgreSQL and existing ADC. Never source arbitrary manifest shell code."""
import json
import os
from pathlib import Path
import sys


def configure(path: Path) -> None:
    values = {}
    for raw in path.read_text().splitlines():
        key, sep, value = raw.strip().removeprefix("export ").partition("=")
        if sep:
            value = value.strip()
            if len(value) > 1 and value[0] in ("'", '"') and value[-1] == value[0]:
                value = value[1:-1]
            values[key.strip()] = value

    def pick(*keys: str) -> str:
        return next((values[k] for k in keys if values.get(k)), "")

    project = pick("GOOGLE_CLOUD_PROJECT", "PROJECT_ID", "GCP_PROJECT", "PROJECT")
    if project != "mandivoice":
        raise SystemExit("Expected the mandivoice project in the deployment manifest")
    os.environ.update(GOOGLE_CLOUD_PROJECT=project, MARKET_LIVE="0",
                      REVIEW_VOICE_VERIFIED_LOCALES="", STT_PROVIDER="", TTS_PROVIDER="", LLM_PROVIDER="")
    model = pick("LLM_MODEL", "GEMINI_MODEL", "GEMINI_MODEL_ID")
    location = pick("GOOGLE_MODEL_LOCATION", "GEMINI_LOCATION", "VERTEX_LOCATION", "LLM_LOCATION")
    if model and location:
        os.environ.update(LLM_PROVIDER="google", LLM_MODEL=model, GOOGLE_MODEL_LOCATION=location)
    voices = pick("TTS_VOICE", "TTS_VOICES_JSON")
    if not voices:
        voices = json.dumps({lang: name for lang in ("en","hi","te")
            if (name := pick("TTS_VOICE_"+lang.upper(), "TTS_"+lang.upper()+"_VOICE"))})
    os.environ.update(TTS_PROVIDER="google", TTS_VOICE=voices)
    verified = pick("STT_VERIFIED_LOCALES")
    # Singapore is the owner-tested speech endpoint, independent of the app region.
    if verified:
        values["STT_LOCATION"] = pick("STT_LOCATION") or "asia-southeast1"
        values["STT_MODEL"] = pick("STT_MODEL") or "chirp_2"
    locales = [tag.strip().removesuffix("-IN") for tag in verified.split(",")]
    if pick("STT_LOCATION") and pick("STT_MODEL") and set(locales) <= {"en","hi","te"}:
        os.environ.update(STT_PROVIDER="google", STT_LOCATION=values["STT_LOCATION"],
                          STT_MODEL=values["STT_MODEL"], STT_LOCALES=",".join(locales))


if __name__ == "__main__":
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Set DATABASE_URL privately for the prepared local database")
    configure(Path.home()/"mandivoice-cloud/deployment.env")
    os.environ.update(PYTHONPATH=str(Path(__file__).resolve().parents[1]/"backend"),
                      APP_ENV="local", COOKIE_SECURE="0")
    os.execv(sys.executable, [sys.executable, "-m", "bootstrap.serve", "--port", "8010"])
