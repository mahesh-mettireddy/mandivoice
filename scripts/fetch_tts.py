import sys
from pathlib import Path

from huggingface_hub import snapshot_download

REVS = {"english": ("sulabhkatiyar/indic-tiny-tts-english", "eea5d4a578c0f18173825a037487cf9c47ed4247"),
        "hindi": ("sulabhkatiyar/indic-tiny-tts-hindi", "1fb1b108ee6ffb73ee74bd68b283ec13eb39e957"),
        "telugu": ("sulabhkatiyar/indic-tiny-tts-telugu", "fb552545f06d76d7b5d6365827b69c0bda465767")}
root = Path(sys.argv[1])
for lang in sys.argv[2:]:
    repo, rev = REVS[lang]
    snapshot_download(repo, revision=rev, local_dir=str(root / lang), ignore_patterns=["*.safetensors", "assets/*", "samples/*", "onnx/*.onnx"])
    print("code ok", lang, flush=True)
