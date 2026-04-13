"""Parquet read/write, dedup, CSV export with atomic writes."""

import logging
import os
import tempfile
from pathlib import Path

import pandas as pd

logger = logging.getLogger("energy_data.io")


# ---------------------------------------------------------------------------
# Parquet helpers
# ---------------------------------------------------------------------------

def parquet_path(directory: str | Path, source: str, dataset_key: str, area: str) -> Path:
    """Build the standard Parquet file path."""
    filename = f"{source}__{dataset_key}__{area}.parquet"
    return Path(directory) / filename


def read_parquet(path: Path) -> pd.DataFrame:
    """Read a Parquet file."""
    if not path.exists():
        raise FileNotFoundError(f"Parquet file not found: {path}")
    df = pd.read_parquet(path)
    if "utc_timestamp" in df.columns:
        df = df.set_index("utc_timestamp")
    return df


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    """Write a DataFrame to Parquet, ensuring the directory exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    if out.index.name == "utc_timestamp":
        out = out.reset_index()
    out.to_parquet(path, index=False, engine="pyarrow")
    logger.debug("Wrote %d rows to %s", len(out), path)


def upsert_parquet(new_data: pd.DataFrame, path: Path) -> pd.DataFrame:
    """Append new data to an existing Parquet file, deduplicating on index.

    Returns the merged DataFrame.
    """
    try:
        existing = read_parquet(path)
    except FileNotFoundError:
        existing = pd.DataFrame()

    if existing.empty:
        merged = new_data
    else:
        merged = pd.concat([existing, new_data])

    merged = merged[~merged.index.duplicated(keep="last")]
    merged = merged.sort_index()
    write_parquet(merged, path)
    return merged


# ---------------------------------------------------------------------------
# CSV export helpers
# ---------------------------------------------------------------------------

def atomic_write_csv(df: pd.DataFrame, path: Path) -> bool:
    """Write a CSV via a temp file + rename for OneDrive safety.

    Returns True on success, False if the rename failed (file locked).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            suffix=".tmp",
            prefix=path.stem + "_",
            dir=str(path.parent),
        )
        os.close(fd)
        df.to_csv(tmp_path, index=True)
        # Atomic rename (works on POSIX; on Windows, replaces if possible)
        tmp = Path(tmp_path)
        tmp.replace(path)
        logger.debug("Exported %s (%d rows)", path.name, len(df))
        return True
    except OSError as e:
        logger.warning("Could not write %s (file locked?): %s", path.name, e)
        # Clean up temp file if it still exists
        try:
            if tmp_path is not None:
                Path(tmp_path).unlink(missing_ok=True)
        except Exception:
            pass
        return False


def list_parquet_files(directory: str | Path) -> list[Path]:
    """List all .parquet files in a directory."""
    d = Path(directory)
    if not d.exists():
        return []
    return sorted(d.glob("*.parquet"))


def parse_parquet_filename(path: Path) -> dict[str, str] | None:
    """Parse a standard parquet filename into source, dataset_key, area."""
    stem = path.stem
    parts = stem.split("__")
    if len(parts) != 3:
        return None
    return {"source": parts[0], "dataset_key": parts[1], "area": parts[2]}
