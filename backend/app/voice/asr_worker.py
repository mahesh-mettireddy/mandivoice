"""One-shot recognizer process: `python -m app.voice.asr_worker <model> <lang> <max_seconds>`, audio on stdin, JSON on stdout.

On small machines the large model runs here instead of inside the web process. When this process exits the operating system takes
back all of its memory, which the language model needs to stay fast (ADR-022). Audio comes from stdin and is never written to disk.
"""
from __future__ import annotations

import json
import sys

from .asr import AsrBadAudio, AsrProvider


def main() -> int:
    model, lang, max_seconds = sys.argv[1], sys.argv[2], int(sys.argv[3])
    audio = sys.stdin.buffer.read()
    try:
        out = AsrProvider(model).transcribe(audio, lang, max_seconds=max_seconds)
        sys.stdout.write(json.dumps(out, ensure_ascii=False))
        return 0
    except AsrBadAudio as e:
        sys.stdout.write(json.dumps({"error": e.code}))
        return 0
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(json.dumps({"error": "WORKER_FAILED", "detail": f"{type(e).__name__}: {e}"[:200]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
