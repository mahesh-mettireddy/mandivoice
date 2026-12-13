"""Collection is possible on an IST calendar date with any unexpired availability."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def window(
    ready_on: date, available_until: datetime, now: datetime, needed_by: date | None = None
) -> tuple[date, date] | None:
    if available_until <= now:
        return None
    earliest = max(ready_on, now.astimezone(IST).date())
    last = (available_until.astimezone(IST) - timedelta(microseconds=1)).date()
    if needed_by is not None:
        last = min(last, needed_by)
    return (earliest, last) if earliest <= last else None


def compatible(seller: str, buyer: str) -> bool:
    return "BOTH" in (seller, buyer) or seller == buyer


# SQL equivalent for the paginated opportunity query (filter before LIMIT).
OPPORTUNITY_WINDOW = """
    AND GREATEST(:today,l.ready_on)<=d.needed_by
    AND l.available_until>clock_timestamp()
    AND l.available_until>(GREATEST(:today,l.ready_on)::timestamp AT TIME ZONE 'Asia/Kolkata')
    AND (d.pickup_mode='BOTH' OR l.pickup_mode='BOTH' OR d.pickup_mode=l.pickup_mode)
"""
