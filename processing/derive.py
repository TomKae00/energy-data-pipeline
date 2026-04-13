"""Derived / aggregated series — flow summaries, price averages, generation mix."""

import logging
from pathlib import Path
from typing import Iterator

import pandas as pd

from utils.io import list_parquet_files, parse_parquet_filename, read_parquet, write_parquet

logger = logging.getLogger("energy_data.derive")


def _iter_hourly_files(hourly_dir: Path) -> Iterator[tuple[Path, dict[str, str]]]:
    """Yield hourly parquet files together with parsed filename info."""
    for pq_path in list_parquet_files(hourly_dir):
        info = parse_parquet_filename(pq_path)
        if info is None:
            continue
        yield pq_path, info


def _iter_flow_files(hourly_dir: Path) -> Iterator[tuple[Path, dict[str, str]]]:
    """Yield hourly flow files."""
    for pq_path, info in _iter_hourly_files(hourly_dir):
        if "Flow" in info["dataset_key"]:
            yield pq_path, info


def _iter_price_files(hourly_dir: Path) -> Iterator[tuple[Path, dict[str, str]]]:
    """Yield hourly price files."""
    for pq_path, info in _iter_hourly_files(hourly_dir):
        if "Price" in info["dataset_key"]:
            yield pq_path, info


def _iter_generation_files(hourly_dir: Path) -> Iterator[tuple[Path, dict[str, str]]]:
    """Yield hourly generation files excluding installed capacity."""
    for pq_path, info in _iter_hourly_files(hourly_dir):
        ds_key = info["dataset_key"]
        if "Generation" in ds_key and ds_key != "InstalledGenerationCapacity":
            yield pq_path, info


def _get_value_column(df: pd.DataFrame, preferred: list[str] | None = None) -> str | None:
    """Return the first matching preferred column, or a single fallback column."""
    preferred = preferred or []

    for col in preferred:
        if col in df.columns:
            return col

    if len(df.columns) == 1:
        return df.columns[0]

    return None


def _derive_flow_summaries(hourly_dir: Path, derived_dir: Path) -> None:
    """Compute monthly average flow (MW) and total transferred energy (GWh) per border."""
    results: list[pd.DataFrame] = []

    for pq_path, info in _iter_flow_files(hourly_dir):
        border = info["area"]
        ds_key = info["dataset_key"]

        df = read_parquet(pq_path)
        if df.empty:
            continue

        value_col = _get_value_column(df, preferred=["value", "price"])
        if value_col is None:
            logger.debug("Skipping %s: could not determine value column", pq_path.name)
            continue

        monthly = df[[value_col]].resample("MS").agg(["mean", "sum"])
        monthly.columns = ["avg_flow_MW", "total_MWh"]
        monthly["total_GWh"] = monthly["total_MWh"] / 1000
        monthly = monthly.drop(columns=["total_MWh"])
        monthly["border"] = border
        monthly["dataset"] = ds_key

        results.append(monthly)

    if not results:
        return

    combined = pd.concat(results)
    out_path = derived_dir / "flow_summaries.parquet"
    write_parquet(combined, out_path)
    logger.info("Derived flow summaries: %d rows", len(combined))


def _derive_price_averages(hourly_dir: Path, derived_dir: Path) -> None:
    """Compute daily, weekly, monthly, and yearly average spot prices per area."""
    for pq_path, info in _iter_price_files(hourly_dir):
        area = info["area"]

        df = read_parquet(pq_path)
        if df.empty:
            continue

        price_col = _get_value_column(df, preferred=["price"])
        if price_col is None:
            logger.debug("Skipping %s: could not determine price column", pq_path.name)
            continue

        result = pd.DataFrame(index=df.index)
        result["price_hourly"] = df[price_col]

        daily = df[[price_col]].resample("D").mean().rename(columns={price_col: "price_daily"})
        weekly = df[[price_col]].resample("W").mean().rename(columns={price_col: "price_weekly"})
        monthly = df[[price_col]].resample("MS").mean().rename(columns={price_col: "price_monthly"})
        yearly = df[[price_col]].resample("YS").mean().rename(columns={price_col: "price_yearly"})

        for agg_df in [daily, weekly, monthly, yearly]:
            result = result.join(agg_df, how="left")
            col = agg_df.columns[0]
            result[col] = result[col].ffill()

        out_path = derived_dir / f"price_averages__{area}.parquet"
        write_parquet(result, out_path)
        logger.info("Derived price averages for %s: %d rows", area, len(result))


def _derive_generation_mix(hourly_dir: Path, derived_dir: Path) -> None:
    """Compute monthly generation shares (%) per technology per area."""
    for pq_path, info in _iter_generation_files(hourly_dir):
        area = info["area"]

        df = read_parquet(pq_path)
        if df.empty:
            continue

        numeric = df.select_dtypes("number")
        if numeric.empty:
            logger.debug("Skipping %s: no numeric columns", pq_path.name)
            continue

        monthly = numeric.resample("MS").mean()

        row_totals = monthly.sum(axis=1)
        shares = monthly.div(row_totals, axis=0) * 100
        shares = shares.round(2)

        out_path = derived_dir / f"generation_mix__{area}.parquet"
        write_parquet(shares, out_path)
        logger.info("Derived generation mix for %s: %d rows", area, len(shares))


def run_derivations(config: dict) -> None:
    """Run all derivation steps from aligned hourly data."""
    hourly_dir = Path(config["directories"]["aligned"]) / "hourly"
    derived_dir = Path(config["directories"]["derived"])
    derived_dir.mkdir(parents=True, exist_ok=True)

    _derive_flow_summaries(hourly_dir, derived_dir)
    _derive_price_averages(hourly_dir, derived_dir)
    _derive_generation_mix(hourly_dir, derived_dir)