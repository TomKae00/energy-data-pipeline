"""Timezone helpers and date range chunking utilities."""

from datetime import datetime, timedelta

import pandas as pd


def ensure_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=pd.Timestamp.now("UTC").tzinfo)
    return dt.astimezone(pd.Timestamp.now("UTC").tzinfo)


def parse_date(date_str: str) -> pd.Timestamp:
    """Parse a date string into a UTC-aware pandas Timestamp."""
    ts = pd.Timestamp(date_str)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts


def chunk_date_range(
    start: pd.Timestamp, end: pd.Timestamp, max_days: int = 365
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Split a date range into chunks of at most max_days.

    ENTSO-E API has a 1-year max query window. This function chunks
    arbitrary ranges into compliant sub-ranges.
    """
    chunks = []
    current = start
    delta = timedelta(days=max_days)
    while current < end:
        chunk_end = min(current + delta, end)
        chunks.append((current, chunk_end))
        current = chunk_end
    return chunks


def cet_timestamp_index(index: pd.DatetimeIndex, tz: str = "Europe/Copenhagen") -> pd.DatetimeIndex:
    """Convert a UTC DatetimeIndex to CET/CEST for display."""
    return index.tz_convert(tz)
