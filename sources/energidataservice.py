"""Energidataservice.dk adapter.

Fetches Danish balancing and reserves datasets via JSON REST API
with offset/limit pagination. Converts CET timestamps to UTC.
"""

import logging

import pandas as pd
import requests

logger = logging.getLogger("energy_data.sources.energidataservice")

BASE_URL = "https://api.energidataservice.dk/dataset/"
PAGE_LIMIT = 5000


def _detect_sort_column(api_dataset: str) -> str:
    """Detect the correct sort column by fetching a single record."""
    try:
        resp = requests.get(
            f"{BASE_URL}{api_dataset}",
            params={"limit": 1},
            timeout=30,
        )
        resp.raise_for_status()
        records = resp.json().get("records", [])
        if records:
            cols = list(records[0].keys())
            for candidate in ["HourUTC", "TimeUTC", "Minutes15UTC"]:
                if candidate in cols:
                    return candidate
    except Exception:
        pass
    return "HourUTC"


def _fetch_paginated(
    api_dataset: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    limit: int = PAGE_LIMIT,
) -> list[dict]:
    """Fetch all records for a dataset using offset/limit pagination."""
    all_records: list[dict] = []
    offset = 0

    sort_col = _detect_sort_column(api_dataset)

    # Format dates for the API filter
    start_str = start.strftime("%Y-%m-%dT%H:%M")
    end_str = end.strftime("%Y-%m-%dT%H:%M")

    while True:
        url = f"{BASE_URL}{api_dataset}"
        params = {
            "offset": offset,
            "limit": limit,
            "start": start_str,
            "end": end_str,
            "sort": f"{sort_col} asc",
        }

        logger.debug("EDS request: %s offset=%d", api_dataset, offset)

        try:
            resp = requests.get(url, params=params, timeout=120)
            resp.raise_for_status()
        except requests.RequestException as e:
            logger.error("EDS request failed: %s", e)
            break

        data = resp.json()
        records = data.get("records", [])

        if not records:
            break

        all_records.extend(records)
        offset += limit

        # Check if we've fetched all available records
        total = data.get("total", 0)
        if offset >= total:
            break

    logger.debug("EDS fetched %d total records for %s", len(all_records), api_dataset)
    return all_records


def _records_to_dataframe(records: list[dict]) -> pd.DataFrame:
    """Convert API records to a DataFrame with UTC timestamp index.

    The API returns HourUTC and/or HourDK columns. We prefer HourUTC.
    """
    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)

    # Determine timestamp column — datasets use different naming conventions
    utc_col = None
    dk_col = None
    for u, d in [("HourUTC", "HourDK"), ("TimeUTC", "TimeDK"), ("Minutes15UTC", "Minutes15DK")]:
        if u in df.columns:
            utc_col = u
            dk_col = d
            break

    if utc_col:
        df["utc_timestamp"] = pd.to_datetime(df[utc_col], utc=True)
        df = df.drop(columns=[utc_col], errors="ignore")
        if dk_col:
            df = df.drop(columns=[dk_col], errors="ignore")
    elif dk_col and dk_col in df.columns:
        df["utc_timestamp"] = (
            pd.to_datetime(df[dk_col])
            .dt.tz_localize("Europe/Copenhagen", ambiguous="infer")
            .dt.tz_convert("UTC")
        )
        df = df.drop(columns=[dk_col], errors="ignore")
    else:
        logger.warning("No recognized timestamp column found in records")
        return pd.DataFrame()

    df = df.set_index("utc_timestamp")
    df = df.sort_index()

    # Drop internal API columns that aren't useful
    drop_cols = [c for c in df.columns if c.startswith("_")]
    if drop_cols:
        df = df.drop(columns=drop_cols, errors="ignore")

    return df


def fetch(
    config: dict,
    ds_key: str,
    ds_meta: dict,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame | None:
    """Fetch a dataset from Energidataservice.dk.

    Returns a DataFrame with utc_timestamp index, or None on failure.
    """
    api_dataset = ds_meta.get("api_dataset", ds_key)

    records = _fetch_paginated(api_dataset, start, end)
    if not records:
        return None

    df = _records_to_dataframe(records)
    if df.empty:
        return None

    return df
