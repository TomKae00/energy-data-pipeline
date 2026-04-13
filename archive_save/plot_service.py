"""Plot service — validate data availability and delegate plotting."""

from pathlib import Path

import pandas as pd

from plotting.charts import (
    plot_flow,
    plot_genmix,
    plot_price_comparison,
    plot_price_duration,
    plot_price_heatmap,
    plot_price_timeseries,
)
from storage.registry import DataRegistry


def _check_aligned_requirement(
    registry: DataRegistry,
    dataset_key: str,
    area: str,
    resolution: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> None:
    """Ensure aligned cache exists and is valid for a request."""
    result = registry.check_aligned_cache(
        dataset_key=dataset_key,
        area=area,
        resolution=resolution,
        start=start,
        end=end,
    )

    if result.is_valid:
        return

    # --------------------------------------------------
    # Check whether raw data exists
    # --------------------------------------------------
    raw_path = registry.find_raw_file(dataset_key, area)

    # --------------------------------------------------
    # Case 1: aligned missing AND raw missing
    # --------------------------------------------------
    if result.status == "missing" and raw_path is None:
        raise ValueError(
            f"No aligned {resolution} data found for {dataset_key} in {area}, "
            f"and no raw data is available.\n\n"
            f"Run:\n"
            f"  python cli.py fetch --dataset {dataset_key} --area {area} --start {start.date()}\n"
            f"  python cli.py align --dataset {dataset_key} --area {area}"
        )

    # --------------------------------------------------
    # Case 2: aligned missing BUT raw exists
    # --------------------------------------------------
    if result.status == "missing" and raw_path is not None:
        raise ValueError(
            f"No aligned {resolution} data found for {dataset_key} in {area}, "
            f"but raw data exists.\n\n"
            f"Run:\n"
            f"  python cli.py align --dataset {dataset_key} --area {area}"
        )

    # --------------------------------------------------
    # Case 3: insufficient range
    # --------------------------------------------------
    if result.status == "insufficient_range":
        raise ValueError(
            f"Aligned {resolution} data for {dataset_key} in {area} does not fully cover "
            f"{start.date()} → {end.date()}.\n"
            f"{result.reason}\n\n"
            f"Either:\n"
            f"  - extend your data via fetch + align\n"
            f"  - or adjust --start/--end"
        )

    # --------------------------------------------------
    # Case 4: stale
    # --------------------------------------------------
    if result.status == "stale":
        raise ValueError(
            f"Aligned data is stale for {dataset_key} in {area}.\n"
            f"{result.reason}\n\n"
            f"Run:\n"
            f"  python cli.py align --dataset {dataset_key} --area {area}"
        )

    # --------------------------------------------------
    # Case 5: corrupted / empty
    # --------------------------------------------------
    if result.status in {"corrupted", "empty", "invalid_index"}:
        raise ValueError(
            f"Aligned data for {dataset_key} in {area} is not usable.\n"
            f"{result.reason}\n\n"
            f"Delete cache and rerun:\n"
            f"  python cli.py clean --aligned\n"
            f"  python cli.py align --dataset {dataset_key} --area {area}"
        )

    raise ValueError(result.reason or "Unknown cache validation error.")

def run_price_timeseries_plot(
    areas: list[str],
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Validate inputs and create a price time series plot."""
    registry = DataRegistry(config)

    for area in areas:
        _check_aligned_requirement(
            registry=registry,
            dataset_key="DayAheadPrices",
            area=area,
            resolution=resolution,
            start=start,
            end=end,
        )

    plot_price_timeseries(
        areas=areas,
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start,
        end=end,
        resolution=resolution,
        show=show,
    )


def run_price_comparison_plot(
    area1: str,
    area2: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Validate inputs and create a price comparison plot."""
    registry = DataRegistry(config)

    for area in [area1, area2]:
        _check_aligned_requirement(
            registry=registry,
            dataset_key="DayAheadPrices",
            area=area,
            resolution=resolution,
            start=start,
            end=end,
        )

    plot_price_comparison(
        area1=area1,
        area2=area2,
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start,
        end=end,
        resolution=resolution,
        show=show,
    )


def run_flow_plot(
    border: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Validate inputs and create a flow plot."""
    registry = DataRegistry(config)

    _check_aligned_requirement(
        registry=registry,
        dataset_key="CrossBorderPhysicalFlows",
        area=border,
        resolution=resolution,
        start=start,
        end=end,
    )

    plot_flow(
        border=border,
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start,
        end=end,
        resolution=resolution,
        show=show,
    )


def run_genmix_plot(
    area: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Validate inputs and create a generation mix plot."""
    registry = DataRegistry(config)

    _check_aligned_requirement(
        registry=registry,
        dataset_key="ActualGenerationPerType",
        area=area,
        resolution=resolution,
        start=start,
        end=end,
    )

    plot_genmix(
        area=area,
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start,
        end=end,
        resolution=resolution,
        show=show,
    )


def run_price_duration_plot(
    area: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Validate inputs and create a price duration plot."""
    registry = DataRegistry(config)

    _check_aligned_requirement(
        registry=registry,
        dataset_key="DayAheadPrices",
        area=area,
        resolution=resolution,
        start=start,
        end=end,
    )

    plot_price_duration(
        area=area,
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start,
        end=end,
        resolution=resolution,
        show=show,
    )


def run_price_heatmap_plot(
    area: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Validate inputs and create a price heatmap plot."""
    registry = DataRegistry(config)

    _check_aligned_requirement(
        registry=registry,
        dataset_key="DayAheadPrices",
        area=area,
        resolution=resolution,
        start=start,
        end=end,
    )

    plot_price_heatmap(
        area=area,
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start,
        end=end,
        resolution=resolution,
        show=show,
    )