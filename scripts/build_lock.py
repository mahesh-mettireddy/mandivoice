"""Write models.lock.json from the Hugging Face tree API at pinned revisions (TASK-2.1).

Every file gets a size and a checksum: sha256 for LFS files, git blob sha1 for the rest.
Run: backend/.venv/Scripts/python.exe scripts/build_lock.py
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx

SKIP = ("README.md", ".gitattributes", "assets/", "samples/", ".safetensors", ".pt", ".pth", "LICENSE.md")
MODELS = [
    {"id": "llm", "repo": "ggml-org/Qwen3-1.7B-GGUF", "rev": "daeb8e2d528a760970442092f6bf1e55c3b659eb", "dest": "llm",
     "only": ["Qwen3-1.7B-Q4_K_M.gguf"], "licence": "Apache-2.0"},
    {"id": "asr-small", "repo": "Systran/faster-whisper-small", "rev": "536b0662742c02347bc0e980a01041f333bce120", "dest": "asr/small",
     "only": ["model.bin", "config.json", "tokenizer.json", "vocabulary.txt"], "licence": "MIT"},
    {"id": "asr-turbo", "repo": "deepdml/faster-whisper-large-v3-turbo-ct2", "rev": "4df90f75321148c3a29a9e2351b7ddf8f5b115a8", "dest": "asr/turbo",
     "only": ["model.bin", "config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"], "licence": "MIT"},
    {"id": "tts-english", "repo": "sulabhkatiyar/indic-tiny-tts-english", "rev": "eea5d4a578c0f18173825a037487cf9c47ed4247", "dest": "tts/english", "licence": "CC-BY-4.0"},
    {"id": "tts-hindi", "repo": "sulabhkatiyar/indic-tiny-tts-hindi", "rev": "1fb1b108ee6ffb73ee74bd68b283ec13eb39e957", "dest": "tts/hindi", "licence": "CC-BY-4.0"},
    {"id": "tts-telugu", "repo": "sulabhkatiyar/indic-tiny-tts-telugu", "rev": "fb552545f06d76d7b5d6365827b69c0bda465767", "dest": "tts/telugu", "licence": "CC-BY-4.0"},
]


def main() -> None:
    out = []
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        for m in MODELS:
            r = c.get(f"https://huggingface.co/api/models/{m['repo']}/tree/{m['rev']}", params={"recursive": "1"})
            r.raise_for_status()
            files = []
            for e in r.json():
                if e["type"] != "file":
                    continue
                p = e["path"]
                if m.get("only") and p not in m["only"]:
                    continue
                if not m.get("only") and any(s in p for s in SKIP):
                    continue
                f = {"path": p, "size": e["size"]}
                if e.get("lfs"):
                    f["sha256"] = e["lfs"]["oid"]
                else:
                    f["git_sha1"] = e["oid"]
                files.append(f)
            if m.get("only") and len(files) != len(m["only"]):
                raise SystemExit(f"{m['id']}: missing files, got {[f['path'] for f in files]}")
            out.append({"id": m["id"], "repo": m["repo"], "revision": m["rev"], "dest": m["dest"], "licence": m["licence"],
                        "files": sorted(files, key=lambda x: x["path"])})
            print(m["id"], len(files), "files", sum(f["size"] for f in files) // 1_000_000, "MB")
    Path(__file__).resolve().parent.parent.joinpath("models.lock.json").write_text(json.dumps({"version": 1, "models": out}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
