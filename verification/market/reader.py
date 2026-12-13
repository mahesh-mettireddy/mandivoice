"""Read-only AGMARKNET snapshot and manifest reader (G03/C08)."""

from __future__ import annotations

import gzip
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SnapshotManifest:
    file: str | None
    sha256: str | None
    declared_rows: int | None
    source: str | None
    licence: str | None
    attribution: str | None
    source_version: str | None
    retrieved_at: str | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class SnapshotData:
    snapshot_path: Path
    manifest_path: Path | None
    manifest: SnapshotManifest | None
    actual_sha256: str
    sha256_verified: bool | None
    row_count_verified: bool | None
    rows: tuple[dict[str, Any], ...]


def load_snapshot(
    snapshot_path: Path,
    manifest_path: Path | None = None,
) -> SnapshotData:
    """Load a compressed or plain JSONL snapshot and verify manifest hash/row counts."""
    if not snapshot_path.exists():
        raise FileNotFoundError(f"Snapshot file not found: {snapshot_path}")

    raw_bytes = snapshot_path.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()

    manifest: SnapshotManifest | None = None
    if manifest_path is not None and manifest_path.exists():
        m_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = SnapshotManifest(
            file=m_raw.get("file"),
            sha256=m_raw.get("sha256"),
            declared_rows=m_raw.get("rows"),
            source=m_raw.get("source"),
            licence=m_raw.get("licence"),
            attribution=m_raw.get("attribution"),
            source_version=m_raw.get("source_version"),
            retrieved_at=m_raw.get("retrieved_at"),
            raw=m_raw,
        )

    rows: list[dict[str, Any]] = []
    if snapshot_path.suffix == ".gz":
        with gzip.open(snapshot_path, "rt", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, 1):
                text = line.strip()
                if not text:
                    continue
                obj = json.loads(text)
                if not isinstance(obj, dict):
                    raise ValueError(f"Row {line_no} in {snapshot_path} is not a JSON object")
                rows.append(obj)
    else:
        for line_no, line in enumerate(snapshot_path.read_text(encoding="utf-8").splitlines(), 1):
            text = line.strip()
            if not text:
                continue
            obj = json.loads(text)
            if not isinstance(obj, dict):
                raise ValueError(f"Row {line_no} in {snapshot_path} is not a JSON object")
            rows.append(obj)

    sha_ok: bool | None = None
    rows_ok: bool | None = None
    if manifest is not None:
        if manifest.sha256 is not None:
            sha_ok = manifest.sha256 == actual_sha
        if manifest.declared_rows is not None and not isinstance(manifest.declared_rows, bool):
            rows_ok = manifest.declared_rows == len(rows)

    return SnapshotData(
        snapshot_path=snapshot_path,
        manifest_path=manifest_path,
        manifest=manifest,
        actual_sha256=actual_sha,
        sha256_verified=sha_ok,
        row_count_verified=rows_ok,
        rows=tuple(rows),
    )
