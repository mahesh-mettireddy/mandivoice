"""TC-PLAT-02: pinned, checksum-verified, resumable model downloads (R-PLAT-01). No network: httpx.MockTransport."""
import hashlib
import json

import httpx

from app.config import settings
from app.models import manager

BODY = b"model-bytes-" * 1000


def _setup(tmp_path, monkeypatch, served: bytes, sha: str):
    lock = {"version": 1, "models": [{"id": "llm", "repo": "o/r", "revision": "abc", "dest": "llm", "licence": "x",
                                       "files": [{"path": "m.gguf", "size": len(BODY), "sha256": sha}]}]}
    lf = tmp_path / "lock.json"
    lf.write_text(json.dumps(lock))
    monkeypatch.setattr(settings, "lock_file", str(lf))
    monkeypatch.setattr(settings, "models_dir", tmp_path / "models")
    manager._state.clear()
    seen: list[str | None] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.headers.get("range"))
        start = int(req.headers["range"].split("=")[1].rstrip("-")) if "range" in req.headers else 0
        return httpx.Response(206 if start else 200, content=served[start:])

    real = httpx.Client
    monkeypatch.setattr(manager.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"}))
    monkeypatch.setattr(manager.time, "sleep", lambda s: None)
    return seen


def test_download_verifies_and_marks_ok(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, BODY, hashlib.sha256(BODY).hexdigest())
    manager.ensure("llm")
    assert manager._state["llm"]["state"] == "ready"
    assert (tmp_path / "models" / "llm" / "m.gguf").read_bytes() == BODY
    assert (tmp_path / "models" / "llm" / ".ok").exists()
    assert manager.is_complete(manager.load_lock()[0])


def test_corrupt_download_is_rejected_and_never_installed(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, b"x" * len(BODY), hashlib.sha256(BODY).hexdigest())
    manager.ensure("llm")
    assert manager._state["llm"]["state"] == "failed"
    assert not (tmp_path / "models" / "llm" / "m.gguf").exists()
    assert not (tmp_path / "models" / "llm" / ".ok").exists()


def test_partial_file_resumes_with_range_request(tmp_path, monkeypatch):
    seen = _setup(tmp_path, monkeypatch, BODY, hashlib.sha256(BODY).hexdigest())
    d = tmp_path / "models" / "llm"
    d.mkdir(parents=True)
    (d / "m.gguf.part").write_bytes(BODY[:5000])
    manager.ensure("llm")
    assert manager._state["llm"]["state"] == "ready"
    assert seen == ["bytes=5000-"]
    assert (d / "m.gguf").read_bytes() == BODY


def test_status_reports_missing_without_downloading(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, BODY, hashlib.sha256(BODY).hexdigest())
    monkeypatch.setattr(settings, "tts_preload", "")
    monkeypatch.setattr(settings, "asr_model", "small")
    assert manager.status()["llm"]["state"] == "missing"


def test_empty_files_in_the_lock_are_created_without_a_request(tmp_path, monkeypatch):
    seen = _setup(tmp_path, monkeypatch, BODY, hashlib.sha256(BODY).hexdigest())
    lf = tmp_path / "lock.json"
    lock = json.loads(lf.read_text())
    lock["models"][0]["files"].append({"path": "pkg/__init__.py", "size": 0, "git_sha1": "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"})
    lf.write_text(json.dumps(lock))
    manager.ensure("llm")
    assert manager._state["llm"]["state"] == "ready", manager._state["llm"]
    assert (tmp_path / "models" / "llm" / "pkg" / "__init__.py").read_bytes() == b""
    assert len(seen) == 1  # only the real file was requested


def test_lock_file_is_pinned_to_revisions():
    from pathlib import Path
    real = json.loads((Path(__file__).resolve().parents[2] / "models.lock.json").read_text(encoding="utf-8"))
    for m in real["models"]:
        assert len(m["revision"]) == 40
        assert all(("sha256" in f) != ("git_sha1" in f) for f in m["files"])