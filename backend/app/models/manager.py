"""Model manager: anonymous, pinned, checksum-verified downloads with resume and bounded retries (R-PLAT-01, TASK-2.1).

Each model id in models.lock.json is complete when every file has the locked size and checksum.
A `.ok` marker holding the lock fingerprint skips re-hashing on later starts.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from ..config import settings

log = logging.getLogger("mandivoice.models")
RETRIES = 3
_state: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def lock_path() -> Path:
    for p in (Path(settings.lock_file) if settings.lock_file else None, Path(__file__).resolve().parents[3] / "models.lock.json", Path("/app/models.lock.json")):
        if p and p.exists():
            return p
    raise FileNotFoundError("models.lock.json")


def load_lock() -> list[dict[str, Any]]:
    return json.loads(lock_path().read_text(encoding="utf-8"))["models"]


def _fingerprint(m: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([m["repo"], m["revision"], m["files"]], sort_keys=True).encode()).hexdigest()


def _file_ok(path: Path, f: dict[str, Any], full: bool) -> bool:
    if not path.exists() or path.stat().st_size != f["size"]:
        return False
    if not full:
        return True
    return _digest(path, f) == (f.get("sha256") or f.get("git_sha1"))


def _digest(path: Path, f: dict[str, Any]) -> str:
    if "sha256" in f:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def is_complete(m: dict[str, Any]) -> bool:
    d = settings.models_dir / m["dest"]
    marker = d / ".ok"
    if marker.exists() and marker.read_text().strip() == _fingerprint(m):
        return all(_file_ok(d / f["path"], f, full=False) for f in m["files"])
    return False


def _download(m: dict[str, Any], f: dict[str, Any], client: httpx.Client, on_bytes) -> None:
    dest = settings.models_dir / m["dest"] / f["path"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    url = f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{f['path']}"
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            have = part.stat().st_size if part.exists() else 0
            if have > f["size"]:
                part.unlink()
                have = 0
            if f["size"] == 0:
                part.touch()  # empty files (for example __init__.py) need no request
            elif have < f["size"]:
                with client.stream("GET", url, headers={"Range": f"bytes={have}-"} if have else {}) as r:
                    if r.status_code == 200 and have:  # server ignored the range
                        part.unlink()
                        have = 0
                    r.raise_for_status()
                    with part.open("ab") as out:
                        for chunk in r.iter_bytes(1 << 20):
                            out.write(chunk)
                            on_bytes(len(chunk))
            if _file_ok(part, f, full=True):
                part.replace(dest)
                return
            part.unlink(missing_ok=True)
            raise ValueError("checksum mismatch")
        except (httpx.HTTPError, OSError, ValueError) as e:
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"{f['path']}: {type(last).__name__}: {last}")


def ensure(model_id: str) -> None:
    """Download and verify one model id. Safe to call from several threads."""
    m = next(x for x in load_lock() if x["id"] == model_id)
    total = sum(f["size"] for f in m["files"])
    with _lock:
        st = _state.setdefault(model_id, {"state": "missing", "done": 0, "total": total, "error": None})
        if st["state"] in ("downloading", "ready"):
            return
        if is_complete(m):
            st.update(state="ready", done=total)
            return
        st.update(state="downloading", done=0, error=None)

    def add(n: int) -> None:
        st["done"] += n

    try:
        d = settings.models_dir / m["dest"]
        with httpx.Client(timeout=httpx.Timeout(60, read=120), follow_redirects=True, headers={"User-Agent": "MandiVoice/0.1"}) as c:
            for f in m["files"]:
                p = d / f["path"]
                if _file_ok(p, f, full=True):
                    st["done"] += f["size"]
                    continue
                _download(m, f, c, add)
        (d / ".ok").write_text(_fingerprint(m))
        st.update(state="ready", done=total)
    except Exception as e:  # noqa: BLE001
        log.warning("model %s failed: %s", model_id, e)
        st.update(state="failed", error=str(e)[:200])


def needed_ids() -> list[str]:
    ids = ["llm", f"asr-{settings.asr_model}"]
    from ..voice.asr import parse_routes

    ids += [f"asr-{n}" for n in dict.fromkeys(parse_routes(settings.asr_routes).values()) if n != settings.asr_model]
    names = {"en": "english", "hi": "hindi", "te": "telugu"}
    # every voice is downloaded; TTS_PRELOAD only decides which ones are loaded into memory at start (EGM review F2)
    preload = [c.strip() for c in settings.tts_preload.split(",") if c.strip() in names]
    ids += [f"tts-{names[c]}" for c in dict.fromkeys([*preload, *names])]
    have = {m["id"] for m in load_lock()}
    return [i for i in ids if i in have]


def ensure_all() -> None:
    """Order matters for first-use: LLM answers prices, ASR and the first TTS voice follow."""
    if not settings.auto_download:
        return
    for i in needed_ids():
        ensure(i)


def status() -> dict[str, dict[str, Any]]:
    out = {}
    try:
        ids = needed_ids()
    except FileNotFoundError:
        return {}
    for i in ids:
        s = _state.get(i)
        if s is None:
            m = next(x for x in load_lock() if x["id"] == i)
            ready = is_complete(m)
            s = {"state": "ready" if ready else "missing", "done": 0, "total": sum(f["size"] for f in m["files"]), "error": None}
        out[i] = s
    return out
