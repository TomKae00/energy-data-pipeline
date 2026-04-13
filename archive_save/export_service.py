"""Export service — validate requested inputs when specific filters are given."""

from pathlib import Path

import pandas as pd

from processing.export import run_export
from storage.registry import DataRegistry


def _check_aligned_export_requirement(
    registry: DataRegistry,
    dataset_key: str,
    area: str,
    resolution: str,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
) -> None:
    """Ensure aligned cache exists and is valid for export."""
    # If no explicit time range is given, only require the file to exist.
    if start is None or end is None:
        path = registry.find_aligned_file(dataset_key, area, resolution)
        if path is None:
            raw_path = registry.find_raw_file(dataset_key, area)
            if raw_path is None:
                raise ValueError(
                    f"No aligned {resolution} data found for {dataset_key} in {area}, "
                    f"and no raw data is available.\n\n"
                    f"Run:\n"
                    f"  python cli.py fetch --dataset {dataset_key} --area {area}\n"
                    f"  python cli.py align --dataset {dataset_key} --area {area}"
                )
            raise ValueError(
                f"No aligned {resolution} data found for {dataset_key} in {area}, "
                f"but raw data exists.\n\n"
                f"Run:\n"
                f"  python cli.py align --dataset {dataset_key} --area {area}"
            )
        return

    result = registry.check_aligned_cache(
        dataset_key=dataset_key,
        area=area,
        resolution=resolution,
        start=start,
        end=end,
    )

    if result.is_valid:
        return

    raw_path = registry.find_raw_file(dataset_key, area)

    if result.status == "missing" and raw_path is None:
        raise ValueError(
            f"No aligned {resolution} data found for {dataset_key} in {area}, "
            f"and no raw data is available.\n\n"
            f"Run:\n"
            f"  python cli.py fetch --dataset {dataset_key} --area {area}"
            + (f" --start {start.date()}" if start is not None else "")
            + (f" --end {end.date()}" if end is not None else "")
            + f"\n  python cli.py align --dataset {dataset_key} --area {area}"
        )

    if result.status == "missing" and raw_path is not None:
        raise ValueError(
            f"No aligned {resolution} data found for {dataset_key} in {area}, "
            f"but raw data exists.\n\n"
            f"Run:\n"
            f"  python cli.py align --dataset {dataset_key} --area {area}"
        )

    if result.status == "insufficient_range":
        raise ValueError(
            f"Aligned {resolution} data for {dataset_key} in {area} does not fully cover "
            f"{start.date()} → {end.date()}.\n"
            f"{result.reason}\n\n"
            f"Either:\n"
            f"  - extend your data via fetch + align\n"
            f"  - or adjust --start/--end"
        )

    if result.status == "stale":
        raise ValueError(
            f"Aligned {resolution} data for {dataset_key} in {area} is stale.\n"
            f"{result.reason}\n\n"
            f"Run:\n"
            f"  python cli.py align --dataset {dataset_key} --area {area}"
        )

    if result.status in {"corrupted", "empty", "invalid_index"}:
        raise ValueError(
            f"Aligned {resolution} data for {dataset_key} in {area} is not usable.\n"
            f"{result.reason}\n\n"
            f"Delete cache and rerun:\n"
            f"  python cli.py clean --aligned\n"
            f"  python cli.py align --dataset {dataset_key} --area {area}"
        )

    raise ValueError(result.reason or "Unknown aligned cache validation error.")


def _check_requested_export_requirements(
    config: dict,
    dataset_filter: str | None,
    area_filter: str | None,
    resolution_filter: str | None,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
) -> None:
    """Validate export inputs only when dataset and area are explicitly requested."""
    # Broad export should just export whatever exists.
    if not dataset_filter or not area_filter:
        return

    registry = DataRegistry(config)
    resolutions = [resolution_filter] if resolution_filter else ["hourly", "quarterly"]

    for resolution in resolutions:
        _check_aligned_export_requirement(
            registry=registry,
            dataset_key=dataset_filter,
            area=area_filter,
            resolution=resolution,
            start=start,
            end=end,
        )


def run_export_service(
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
    """Validate requested export inputs and run the export pipeline."""
    _check_requested_export_requirements(
        config=config,
        dataset_filter=dataset_filter,
        area_filter=area_filter,
        resolution_filter=resolution_filter,
        start=start,
        end=end,
    )

    run_export(
        config=config,
        datasets=datasets,
        export_dir=export_dir,
        source_filter=source_filter,
        dataset_filter=dataset_filter,
        area_filter=area_filter,
        resolution_filter=resolution_filter,
        start=start,
        end=end,
    )