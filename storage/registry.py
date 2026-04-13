"""Registry and cache validation helpers for stored data files."""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from storage.paths import get_raw_dir, get_aligned_dir, get_derived_dir, get_plots_dir
from utils.io import list_parquet_files, parse_parquet_filename, read_parquet


@dataclass
class CacheCheckResult:
    """Result of checking whether a cache file is valid for a given request."""

    status: str
    path: Path | None
    reason: str | None = None

    @property
    def is_valid(self) -> bool:
        """Return True if the cache file is valid for the request."""
        return self.status == "valid"


class DataRegistry:
    """Registry for discovering stored files and validating cache suitability."""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.raw_dir = get_raw_dir(config)
        self.aligned_dir = get_aligned_dir(config)
        self.derived_dir = get_derived_dir(config)
        self.plots_dir = get_plots_dir(config)

    # ------------------------------------------------------------------
    # File discovery
    # ------------------------------------------------------------------

    def list_raw_files(self) -> list[Path]:
        """Return all raw parquet files."""
        return list_parquet_files(self.raw_dir)

    def list_aligned_files(self, resolution: str | None = None) -> list[Path]:
        """Return aligned parquet files, optionally filtered by resolution."""
        if resolution is not None:
            return list_parquet_files(self.aligned_dir / resolution)

        files: list[Path] = []
        if not self.aligned_dir.exists():
            return files

        for subdir in self.aligned_dir.iterdir():
            if subdir.is_dir():
                files.extend(list_parquet_files(subdir))
        return sorted(files)

    def list_derived_files(self) -> list[Path]:
        """Return all derived parquet files."""
        return list_parquet_files(self.derived_dir)

    def find_raw_file(self, dataset_key: str, area: str) -> Path | None:
        """Find a raw parquet file matching dataset and area."""
        return self._find_matching_file(
            files=self.list_raw_files(),
            dataset_key=dataset_key,
            area=area,
        )

    def find_aligned_file(self, dataset_key: str, area: str, resolution: str) -> Path | None:
        """Find an aligned parquet file matching dataset, area, and resolution."""
        return self._find_matching_file(
            files=self.list_aligned_files(resolution=resolution),
            dataset_key=dataset_key,
            area=area,
        )

    def find_derived_file(self, dataset_key: str, area: str) -> Path | None:
        """Find a derived parquet file matching dataset and area."""
        return self._find_matching_file(
            files=self.list_derived_files(),
            dataset_key=dataset_key,
            area=area,
        )

    # ------------------------------------------------------------------
    # Cache validation
    # ------------------------------------------------------------------

    def check_raw_cache(
        self,
        dataset_key: str,
        area: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> CacheCheckResult:
        """Check whether raw cache is valid for the requested range."""
        path = self.find_raw_file(dataset_key, area)

        if path is None:
            return CacheCheckResult(
                status="missing",
                path=None,
                reason="No raw file found",
            )

        return self._check_tabular_cache_file(
            path=path,
            dataset_key=dataset_key,
            area=area,
            start=start,
            end=end,
            compare_to=None,
        )

    def check_aligned_cache(
        self,
        dataset_key: str,
        area: str,
        resolution: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> CacheCheckResult:
        """Check whether aligned cache is valid for the requested range."""
        path = self.find_aligned_file(dataset_key, area, resolution)

        if path is None:
            return CacheCheckResult(
                status="missing",
                path=None,
                reason="No aligned file found",
            )

        return self._check_tabular_cache_file(
            path=path,
            dataset_key=dataset_key,
            area=area,
            start=start,
            end=end,
            compare_to=self.find_raw_file(dataset_key, area),
        )

    def check_derived_cache(
        self,
        dataset_key: str,
        area: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> CacheCheckResult:
        """Check whether derived cache is valid for the requested range."""
        path = self.find_derived_file(dataset_key, area)

        if path is None:
            return CacheCheckResult(
                status="missing",
                path=None,
                reason="No derived file found",
            )

        return self._check_tabular_cache_file(
            path=path,
            dataset_key=dataset_key,
            area=area,
            start=start,
            end=end,
            compare_to=None,
        )

    # ------------------------------------------------------------------
    # Cleanup helpers
    # ------------------------------------------------------------------

    def remove_file(self, path: Path, logger) -> None:
        """Delete a file if it exists."""
        if not path.exists():
            logger.info("File does not exist, skipping: %s", path)
            return
        try:
            path.unlink()
            logger.info("Deleted file: %s", path)
        except Exception as exc:
            logger.error("Failed to delete %s: %s", path, exc)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _find_matching_file(
        self,
        files: list[Path],
        dataset_key: str,
        area: str,
    ) -> Path | None:
        """Find first file matching dataset and area."""
        for path in files:
            info = parse_parquet_filename(path)
            if not info:
                continue
            if info["dataset_key"] == dataset_key and info["area"] == area:
                return path
        return None

    def _check_tabular_cache_file(
            self,
            path: Path,
            dataset_key: str,
            area: str,
            start: pd.Timestamp,
            end: pd.Timestamp,
            compare_to: Path | None = None,
    ) -> CacheCheckResult:
        """Validate a parquet cache file for dataset, area, and requested time range."""
        try:
            df = read_parquet(path)
        except Exception as exc:
            return CacheCheckResult(
                status="corrupted",
                path=path,
                reason=f"Could not read file: {exc}",
            )

        if df.empty:
            return CacheCheckResult(
                status="empty",
                path=path,
                reason="File is empty",
            )

        if not isinstance(df.index, pd.DatetimeIndex):
            return CacheCheckResult(
                status="invalid_index",
                path=path,
                reason="Index is not a DatetimeIndex",
            )

        available_start = df.index.min()
        available_end = df.index.max()

        if available_start > start or available_end < end:
            return CacheCheckResult(
                status="insufficient_range",
                path=path,
                reason=(
                    f"Available range: {available_start.date()} → {available_end.date()}"
                ),
            )

        if compare_to is not None and compare_to.exists():
            try:
                cache_mtime = path.stat().st_mtime
                source_mtime = compare_to.stat().st_mtime
                if cache_mtime < source_mtime:
                    return CacheCheckResult(
                        status="stale",
                        path=path,
                        reason="Cache is older than raw data",
                    )
            except Exception:
                pass

        return CacheCheckResult(
            status="valid",
            path=path,
            reason=None,
        )