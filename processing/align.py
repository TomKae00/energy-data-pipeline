"""Time alignment — resample raw data to quarter-hourly (15-min) and hourly."""

import logging
from pathlib import Path
from typing import Iterator

import pandas as pd

from utils.io import (
    list_parquet_files,
    parse_parquet_filename,
    read_parquet,
    write_parquet,
)

logger = logging.getLogger("energy_data.align")

# Resolutions that should not be resampled (kept as-is in separate files)
SKIP_RESOLUTIONS = {"P1M", "P1Y", "P1D"}


def _detect_resolution(df: pd.DataFrame) -> str | None:
    """Detect the time resolution of a DataFrame from its index."""
    if df.empty or len(df) < 2:
        return None

    diffs = df.index.to_series().diff().dropna()
    if diffs.empty:
        return None

    median_diff = diffs.median()
    minutes = median_diff.total_seconds() / 60

    if minutes <= 15:
        return "PT15M"
    if minutes <= 30:
        return "PT30M"
    if minutes <= 60:
        return "PT60M"
    if minutes <= 1440:
        return "P1D"
    return "P1M"


def _resample_to_hourly(df: pd.DataFrame, detected_res: str) -> pd.DataFrame:
    """Resample a DataFrame to hourly resolution.

    - Sub-hourly price data: simple mean (volume-weighted if volume column exists)
    - Sub-hourly flow/generation data: mean
    - Hourly data: pass through
    - Coarser-than-hourly data: skip
    """
    if detected_res == "PT60M":
        return df

    if detected_res in {"P1D", "P1M", "P1Y"}:
        return pd.DataFrame()

    has_price = "price" in df.columns
    has_volume = "volume" in df.columns

    if has_price and has_volume:
        result = pd.DataFrame(index=df.resample("h").first().index)
        numerator = (df["price"] * df["volume"]).resample("h").sum()
        denominator = df["volume"].resample("h").sum()

        result["price"] = numerator / denominator.replace(0, float("nan"))

        other_cols = [
            c for c in df.select_dtypes("number").columns
            if c not in {"price", "volume"}
        ]
        if other_cols:
            other_hourly = df[other_cols].resample("h").mean()
            result = result.join(other_hourly)

        result["volume"] = denominator
        return result

    numeric = df.select_dtypes("number")
    return numeric.resample("h").mean().dropna(how="all")


def _resample_to_quarter_hourly(df: pd.DataFrame, detected_res: str) -> pd.DataFrame:
    """Resample a DataFrame to 15-minute resolution.

    Note:
        The project currently stores 15-minute aligned data under the
        directory name 'quarterly', meaning quarter-hourly, not quarter-yearly.

    - 15-min: pass through
    - 30-min: forward-fill to 15-min
    - hourly: forward-fill to 15-min
    - sub-15-min: average to 15-min
    - coarser-than-hourly data: skip
    """
    if detected_res == "PT15M":
        return df

    if detected_res in {"P1D", "P1M", "P1Y"}:
        return pd.DataFrame()

    numeric = df.select_dtypes("number")

    if detected_res == "PT30M":
        return numeric.resample("15min").ffill()

    if detected_res == "PT60M":
        return numeric.resample("15min").ffill()

    return numeric.resample("15min").mean().dropna(how="all")


def _iter_matching_raw_files(
    raw_dir: Path,
    source_filter: str | None,
    dataset_filter: str | None,
    area_filter: str | None,
) -> Iterator[tuple[Path, dict[str, str]]]:
    """Yield raw parquet files matching the requested filters."""
    for pq_path in list_parquet_files(raw_dir):
        info = parse_parquet_filename(pq_path)
        if info is None:
            continue

        source = info["source"]
        ds_key = info["dataset_key"]
        area = info["area"]

        if source_filter and source != source_filter:
            continue
        if dataset_filter and ds_key != dataset_filter:
            continue
        if area_filter and area != area_filter:
            continue

        yield pq_path, info


def run_alignment(
    config: dict,
    datasets: dict,
    source_filter: str | None = None,
    dataset_filter: str | None = None,
    area_filter: str | None = None,
) -> None:
    """Run alignment on matching raw Parquet files."""
    raw_dir = Path(config["directories"]["raw"])
    aligned_dir = Path(config["directories"]["aligned"])

    hourly_dir = aligned_dir / "hourly"
    quarterly_dir = aligned_dir / "quarterly"  # quarter-hourly (15-min)

    hourly_dir.mkdir(parents=True, exist_ok=True)
    quarterly_dir.mkdir(parents=True, exist_ok=True)

    for pq_path, info in _iter_matching_raw_files(
        raw_dir=raw_dir,
        source_filter=source_filter,
        dataset_filter=dataset_filter,
        area_filter=area_filter,
    ):
        ds_key = info["dataset_key"]

        ds_meta = datasets.get(ds_key, {})
        declared_res = ds_meta.get("resolution", "")

        if declared_res in SKIP_RESOLUTIONS:
            logger.debug("Skipping %s (declared resolution %s)", pq_path.name, declared_res)
            continue

        df = read_parquet(pq_path)
        if df.empty:
            logger.debug("Skipping empty raw file: %s", pq_path.name)
            continue

        detected_res = _detect_resolution(df)
        if detected_res is None:
            logger.warning("Cannot detect resolution for %s", pq_path.name)
            continue

        hourly_df = _resample_to_hourly(df, detected_res)
        if not hourly_df.empty:
            out_path = hourly_dir / pq_path.name
            write_parquet(hourly_df, out_path)
            logger.info("Aligned hourly: %s (%d rows)", pq_path.name, len(hourly_df))

        quarter_hourly_df = _resample_to_quarter_hourly(df, detected_res)
        if not quarter_hourly_df.empty:
            out_path = quarterly_dir / pq_path.name
            write_parquet(quarter_hourly_df, out_path)
            logger.info("Aligned quarterly: %s (%d rows)", pq_path.name, len(quarter_hourly_df))