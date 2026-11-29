"""Quantity, price and money arithmetic. Integer paise per kg, integer grams, no floats (R-MKT-01, ADR-004)."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

GRAMS_PER_UNIT = {"kg": 1000, "quintal": 100_000, "tonne": 1_000_000}
SUPPORTED_UNITS = tuple(GRAMS_PER_UNIT)
MIN_QTY_G = 1_000
MAX_QTY_G = 100_000_000
MAX_PRICE_PAISE_PER_KG = 100_000 * 100


class DomainError(Exception):
    def __init__(self, code: str, message: str = "", **extra: Any):
        super().__init__(message or code)
        self.code = code
        self.extra = extra


def _dec(v: Any) -> Decimal:
    try:
        return v if isinstance(v, Decimal) else Decimal(str(v))
    except Exception as e:  # noqa: BLE001
        raise DomainError("VALIDATION_FAILED", "not a number") from e


def quantity_to_grams(value: Any, unit: str) -> int:
    if unit not in GRAMS_PER_UNIT:
        raise DomainError("UNIT_UNSUPPORTED", f"unit {unit!r} not supported; use kg, quintal or tonne")
    g = (_dec(value) * GRAMS_PER_UNIT[unit]).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    if g < MIN_QTY_G or g > MAX_QTY_G:
        raise DomainError("QUANTITY_OUT_OF_RANGE", "quantity must be between 1 kg and 100,000 kg")
    return int(g)


def price_to_paise_per_kg(value: Any, per: str) -> int:
    """Rupees per kg/quintal/tonne -> integer paise per kg, round half up once."""
    if per not in GRAMS_PER_UNIT:
        raise DomainError("UNIT_UNSUPPORTED", f"price unit {per!r} not supported; use per kg, per quintal or per tonne")
    kg_per_unit = Decimal(GRAMS_PER_UNIT[per]) / 1000
    p = (_dec(value) * 100 / kg_per_unit).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    if p <= 0 or p > MAX_PRICE_PAISE_PER_KG:
        raise DomainError("PRICE_OUT_OF_RANGE", "price must be above zero and at most 100,000 rupees per kg")
    return int(p)


def paise_per_quintal_to_per_kg(paise_per_quintal: int) -> int:
    return int((Decimal(paise_per_quintal) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def total_paise(quantity_g: int, price_paise_per_kg: int) -> int:
    return int((Decimal(quantity_g) * price_paise_per_kg / 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def fmt_rupees(paise: int) -> str:
    r, p = divmod(int(paise), 100)
    return f"{r:,}" if p == 0 else f"{r:,}.{p:02d}"


def fmt_kg(grams: int) -> str:
    kg = Decimal(grams) / 1000
    return f"{kg.normalize():f}" if kg != kg.to_integral() else str(int(kg))


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def hash_obj(obj: Any) -> str:
    return sha256_hex(canonical_json(obj))


_CTRL = re.compile(r"[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def clean_text(s: str, max_len: int) -> str:
    """NFKC, strip control and bidirectional characters, collapse spaces, cap length (R-SEC-01.2)."""
    s = unicodedata.normalize("NFKC", s or "")
    s = _CTRL.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()[:max_len]


_HANDLE = re.compile(r"^[a-z0-9_-]{3,30}$")


def normalize_handle(s: str) -> str:
    h = unicodedata.normalize("NFKC", s or "").casefold().strip()
    if not _HANDLE.match(h):
        raise DomainError("VALIDATION_FAILED", "handle must be 3-30 characters: a-z 0-9 _ -")
    return h


_VARIETY = re.compile(r"[^A-Za-z0-9 ()/.,-]")


def clean_variety(s: str | None) -> str | None:
    if not s:
        return None
    v = _VARIETY.sub("", clean_text(s, 30)).strip()
    return v or None


_PHONE = re.compile(r"^(?:\+?91)?([6-9]\d{9})$")


def normalize_phone(s: str) -> str:
    d = re.sub(r"[\s-]", "", s or "")
    m = _PHONE.match(d)
    if not m:
        raise DomainError("VALIDATION_FAILED", "enter a 10 digit Indian mobile number starting with 6-9")
    return "+91" + m.group(1)
