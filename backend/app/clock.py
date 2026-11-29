"""Injectable clock. Timestamps are fixed-width UTC strings so lexical order is chronological (R-PLAT-05.4)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
_fixed: datetime | None = None


def now() -> datetime:
    return _fixed if _fixed is not None else datetime.now(timezone.utc)


def set_fixed(dt: datetime | None) -> None:
    """Tests only."""
    global _fixed
    _fixed = dt


def iso(dt: datetime | None = None) -> str:
    d = (dt or now()).astimezone(timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


def plus(**kw: float) -> str:
    return iso(now() + timedelta(**kw))


def today_ist() -> date:
    return now().astimezone(IST).date()
