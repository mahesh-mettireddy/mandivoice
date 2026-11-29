"""Build the dated Agmarknet snapshot used as the offline fallback (TASK-3.4).

Fetches every commodity in the lexicon from the keyless mirror and writes data/snapshots/mandi-<date>.jsonl.gz plus manifest.json.
Rebuild on the last day before submission: the mirror keeps only 30 days.
Run: backend/.venv/Scripts/python.exe scripts/build_snapshot.py
"""
from __future__ import annotations

import gzip
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.domain.resolve import _commodities  # noqa: E402
from app.providers.market import ATTRIBUTION, LICENCE, SOURCE_NAME, DharunProvider, ProviderError  # noqa: E402


def main() -> None:
    prov = DharunProvider()
    rows: list[dict] = []
    version = ""
    for e in _commodities():
        for attempt in range(3):
            try:
                out = prov.fetch(commodity=e["name"], limit=1000)
                rows += out["rows"]
                version = version or out.get("source_version", "")
                print(e["name"], len(out["rows"]), flush=True)
                break
            except ProviderError as err:
                print("retry", e["name"], err, flush=True)
                time.sleep(2 * (attempt + 1))
        time.sleep(0.15)
    if not rows:
        raise SystemExit("no rows fetched; snapshot not written")
    now = datetime.now(timezone.utc)
    name = f"mandi-{now:%Y-%m-%d}.jsonl.gz"
    d = ROOT / "data" / "snapshots"
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("mandi-*.jsonl.gz"):
        old.unlink()
    path = d / name
    with gzip.GzipFile(path, "wb", mtime=0) as gz:
        for r in rows:
            gz.write((json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
    (d / "manifest.json").write_text(json.dumps({
        "file": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "rows": len(rows), "source": SOURCE_NAME,
        "licence": LICENCE, "attribution": ATTRIBUTION, "source_version": version,
        "retrieved_at": now.strftime("%Y-%m-%dT%H:%M:%S.000Z")}, indent=1) + "\n", encoding="utf-8")
    print("wrote", name, len(rows), "rows")


if __name__ == "__main__":
    main()
