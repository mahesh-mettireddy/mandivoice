"""Bounded AES-GCM evidence. Key material is never stored with the database."""

from __future__ import annotations

import json
import os
import stat
from base64 import b64decode, b64encode
from pathlib import Path
from typing import Any
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from shared.core import Fault, canonical

Row = dict[str, Any]


def cipher() -> AESGCM:
    try:
        path = Path(os.environ["VOICE_EVIDENCE_KEY_FILE"])
        if not path.is_absolute():
            raise ValueError
        with path.open("rb") as stream:
            mode = os.fstat(stream.fileno()).st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                raise ValueError
            key = stream.read(33)
        if len(key) != 32:
            raise ValueError
        return AESGCM(key)
    except (KeyError, OSError, ValueError):
        raise Fault("EVIDENCE_KEY_UNAVAILABLE", 503) from None


def ready() -> bool:
    try:
        cipher()
        return True
    except Fault:
        return False


def _aad(actor: UUID, attempt: UUID, kind: str) -> bytes:
    return f"mv-evidence-v1|{actor}|{attempt}|{kind}".encode()


def seal(actor: UUID, attempt: UUID, kind: str, data: bytes) -> tuple[bytes, str]:
    nonce = os.urandom(12)
    sealed = cipher().encrypt(nonce, data, _aad(actor, attempt, kind))
    # The detached tag keeps the BYTEA at exactly the original validated length.
    return sealed[:-16], b64encode(nonce + sealed[-16:]).decode("ascii")


def unseal(actor: UUID, attempt: UUID, kind: str, data: bytes, header: str) -> bytes:
    try:
        raw = b64decode(header, validate=True)
        if len(raw) != 28:
            raise ValueError
        return cipher().decrypt(raw[:12], data + raw[12:], _aad(actor, attempt, kind))
    except (ValueError, TypeError, InvalidTag):
        raise Fault("EVIDENCE_INTEGRITY", 503) from None


def protect(actor: UUID, attempt: UUID, kind: str, data: Row) -> str:
    sealed, tag = seal(actor, attempt, kind, canonical(data).encode())
    return tag + "." + b64encode(sealed).decode("ascii")


def restore(actor: UUID, attempt: UUID, kind: str, data: str) -> Row:
    try:
        tag, body = data.split(".", 1)
        value = json.loads(unseal(actor, attempt, kind, b64decode(body, validate=True), tag))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, AttributeError, TypeError):
        raise Fault("EVIDENCE_INTEGRITY", 503) from None
