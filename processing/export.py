"""CSV export — year-split, atomic writes, INDEX.csv generation."""

import logging
from datetime import datetime
from pathlib import Path
from typing import Iterator

import pandas as pd

from utils.io import (
    atomic_write_csv,
    list_parquet_files,
    parse_parquet_filename,
    read_parquet,
)

logger = logging.getLogger("energy_data.export")


def _convert_to_display_tz(df: pd.DataFrame, tz: str) -> pd.DataFrame:
    """Convert UTC index to display timezone for CSV export."""
    out = df.copy()
    if out.index.tz is not None:
        out.index = out.index.tz_convert(tz)
    out.index.name = "timestamp"
    return out


def _split_by_year(df: pd.DataFrame) -> dict[int, pd.DataFrame]:
    """Split a DataFrame into per-year chunks."""
    if df.empty:
        return {}

    years = sorted(df.index.year.unique())
    return {year: df[df.index.year == year] for year in years}


def _slice_time_range(
    df: pd.DataFrame,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
) -> pd.DataFrame:
    """Filter a DataFrame by optional start/end timestamps."""
    if start is not None:
        df = df[df.index >= start]
    if end is not None:
        df = df[df.index <= end]
    return df


def _iter_matching_aligned_files(
    aligned_dir: Path,
    source_filter: str | None,
    dataset_filter: str | None,
    area_filter: str | None,
    resolution_filter: str | None,
) -> Iterator[tuple[Path, dict[str, str], str]]:
    """Yield aligned parquet files matching export filters."""
    for resolution in ["hourly", "quarterly"]:
        if resolution_filter and resolution != resolution_filter:
            continue

        res_dir = aligned_dir / resolution
        for pq_path in list_parquet_files(res_dir):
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

            yield pq_path, info, resolution


def _export_dataframe(
    df: pd.DataFrame,
    export_dir: Path,
    dataset_key: str,
    area: str,
    display_tz: str,
    index_rows: list[dict],
    resolution: str = "",
    description: str = "",
    source: str = "",
) -> None:
    """Export a single DataFrame as year-split CSVs."""
    df_display = _convert_to_display_tz(df, display_tz)
    year_chunks = _split_by_year(df_display)

    for year, year_df in year_chunks.items():
        filename = f"{dataset_key}__{area}__{year}.csv"
        path = export_dir / filename
        success = atomic_write_csv(year_df, path)

        if success:
            index_rows.append(
                {
                    "filename": filename,
                    "dataset": dataset_key,
                    "source": source,
                    "area": area,
                    "year": year,
                    "resolution": resolution,
                    "description": description,
                    "last_updated": datetime.now().isoformat(timespec="seconds"),
                }
            )


def _export_derived(
    derived_dir: Path,
    export_dir: Path,
    display_tz: str,
    index_rows: list[dict],
) -> None:
    """Export derived files (small files, no year-split needed)."""
    for pq_path in list_parquet_files(derived_dir):
        df = read_parquet(pq_path)
        if df.empty:
            continue

        stem = pq_path.stem
        df_display = _convert_to_display_tz(df, display_tz)

        filename = f"{stem}.csv"
        path = export_dir / filename
        success = atomic_write_csv(df_display, path)

        if success:
            index_rows.append(
                {
                    "filename": filename,
                    "dataset": stem,
                    "source": "derived",
                    "area": "",
                    "year": "",
                    "resolution": "",
                    "description": "Derived/aggregated data",
                    "last_updated": datetime.now().isoformat(timespec="seconds"),
                }
            )


def _write_index(export_dir: Path, index_rows: list[dict]) -> None:
    """Write INDEX.csv summarizing all exported files."""
    if not index_rows:
        return

    df = pd.DataFrame(index_rows)
    df = df.sort_values(["dataset", "area", "year"])
    path = export_dir / "INDEX.csv"
    atomic_write_csv(df.set_index("filename"), path)
    logger.info("Wrote INDEX.csv with %d entries", len(df))


def _write_readme(export_dir: Path, display_tz: str) -> None:
    """Write a README.txt explaining the export folder."""
    text = f"""European Energy Data Export
==========================

This folder contains exported energy market data as CSV files.

Folder structure:
  - Files are named: DatasetName__Area__Year.csv
  - Derived/aggregated files use descriptive names without year splitting.
  - INDEX.csv lists all available files with metadata.

Timestamps:
  - All timestamps are in {display_tz} (CET/CEST).
  - Format: ISO 8601 (YYYY-MM-DD HH:MM:SS+XX:XX).

Data sources:
  - ENTSO-E Transparency Platform (prices, generation, flows, load)
  - Energidataservice.dk (Danish balancing & reserves)

Data is updated periodically. Check the last_updated column in INDEX.csv
for the most recent export date of each file.

Contact: [Set contact info in config.yaml or update this file]
"""
    path = export_dir / "README.txt"
    path.write_text(text, encoding="utf-8")
    logger.info("Wrote README.txt")


def run_export(
    config: dict,
    datasets: dict,
    export_dir: Path,
    source_filter: str | None = None,
    dataset_filter: str | None = None,
    area_filter: str | None = None,
    resolution_filter: str | None = None,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
) -> None:
    """Run the full CSV export pipeline."""
    display_tz = config.get("display_timezone", "Europe/Copenhagen")
    aligned_dir = Path(config["directories"]["aligned"])
    derived_dir = Path(config["directories"]["derived"])

    export_dir.mkdir(parents=True, exist_ok=True)
    index_rows: list[dict] = []

    for pq_path, info, resolution in _iter_matching_aligned_files(
        aligned_dir=aligned_dir,
        source_filter=source_filter,
        dataset_filter=dataset_filter,
        area_filter=area_filter,
        resolution_filter=resolution_filter,
    ):
        ds_key = info["dataset_key"]
        area = info["area"]
        source = info["source"]

        ds_meta = datasets.get(ds_key, {})
        df = read_parquet(pq_path)
        if df.empty:
            continue

        df = _slice_time_range(df, start, end)
        if df.empty:
            continue

        _export_dataframe(
            df=df,
            export_dir=export_dir,
            dataset_key=ds_key,
            area=area,
            display_tz=display_tz,
            index_rows=index_rows,
            resolution=resolution,
            description=ds_meta.get("description", ""),
            source=source,
        )

    _export_derived(derived_dir, export_dir, display_tz, index_rows)
    _write_index(export_dir, index_rows)
    _write_readme(export_dir, display_tz)

    logger.info("Exported %d files to %s", len(index_rows), export_dir)