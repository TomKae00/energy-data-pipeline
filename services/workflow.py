"""Workflow orchestration for align, plot, and export."""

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
from processing.align import run_alignment
from processing.derive import run_derivations
from processing.export import run_export
from processing.fetch import run_fetch
from storage.registry import DataRegistry
from utils.io import parse_parquet_filename


def ensure_aligned_available(
    registry: DataRegistry,
    dataset_key: str,
    area: str,
    resolution: str,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
) -> None:
    """Ensure aligned data is available and valid, raising actionable errors."""
    if start is None or end is None:
        path = registry.find_aligned_file(dataset_key, area, resolution)
        if path is not None:
            return

        raw_path = registry.find_raw_file(dataset_key, area)
        if raw_path is None:
            raise ValueError(_msg_fetch_and_align(dataset_key, area, resolution, start, end))
        raise ValueError(_msg_align_only(dataset_key, area, resolution))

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

    if result.status == "missing":
        if raw_path is None:
            raise ValueError(_msg_fetch_and_align(dataset_key, area, resolution, start, end))
        raise ValueError(_msg_align_only(dataset_key, area, resolution))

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

    raise ValueError(result.reason or "Unknown cache validation error.")


def raw_file_matches_request(
    dataset_key: str,
    area: str,
    dataset_filter: str | None,
    area_filter: str | None,
) -> bool:
    """Check whether a dataset/area matches request filters."""
    if dataset_filter and dataset_key != dataset_filter:
        return False
    if area_filter and area != area_filter:
        return False
    return True


def _msg_fetch_and_align(
    dataset_key: str,
    area: str,
    resolution: str,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
) -> str:
    fetch_cmd = f"python cli.py fetch --dataset {dataset_key} --area {area}"
    if start is not None:
        fetch_cmd += f" --start {start.date()}"
    if end is not None:
        fetch_cmd += f" --end {end.date()}"

    return (
        f"No aligned {resolution} data found for {dataset_key} in {area}, "
        f"and no raw data is available.\n\n"
        f"Run:\n"
        f"  {fetch_cmd}\n"
        f"  python cli.py align --dataset {dataset_key} --area {area}"
    )


def _msg_align_only(dataset_key: str, area: str, resolution: str) -> str:
    return (
        f"No aligned {resolution} data found for {dataset_key} in {area}, "
        f"but raw data exists.\n\n"
        f"Run:\n"
        f"  python cli.py align --dataset {dataset_key} --area {area}"
    )


# ------------------------------------------------------------------
# Plot workflows
# ------------------------------------------------------------------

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
    registry = DataRegistry(config)
    for area in areas:
        ensure_aligned_available(registry, "DayAheadPrices", area, resolution, start, end)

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
    registry = DataRegistry(config)
    for area in [area1, area2]:
        ensure_aligned_available(registry, "DayAheadPrices", area, resolution, start, end)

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
    registry = DataRegistry(config)
    ensure_aligned_available(registry, "CrossBorderPhysicalFlows", border, resolution, start, end)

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
    registry = DataRegistry(config)
    ensure_aligned_available(registry, "ActualGenerationPerType", area, resolution, start, end)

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
    registry = DataRegistry(config)
    ensure_aligned_available(registry, "DayAheadPrices", area, resolution, start, end)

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
    registry = DataRegistry(config)
    ensure_aligned_available(registry, "DayAheadPrices", area, resolution, start, end)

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


def ensure_raw_fetch_needed(
    registry: DataRegistry,
    dataset_key: str,
    area: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> tuple[bool, str]:
    """
    Check whether raw fetch is needed for a dataset/area/time range.

    Returns:
        (needs_fetch, reason)
    """
    result = registry.check_raw_cache(
        dataset_key=dataset_key,
        area=area,
        start=start,
        end=end,
    )

    if result.status == "valid":
        return False, "raw data already covers requested range"

    if result.status == "missing":
        return True, "raw file is missing"

    if result.status == "insufficient_range":
        return True, result.reason or "raw data does not fully cover requested range"

    if result.status in {"corrupted", "empty", "invalid_index"}:
        return True, result.reason or "raw file is not usable"

    return True, result.reason or "unknown raw cache state"

# ------------------------------------------------------------------
# Fetch workflow
# ------------------------------------------------------------------

def run_fetch_workflow(
    config: dict,
    datasets: dict,
    raw_dir: Path,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    source_filter: str | None = None,
    dataset_filter: str | None = None,
    area_filter: str | None = None,
    logger=None,
) -> None:
    """Run fetch only when matching raw data does not already cover the requested range."""
    from processing.fetch import run_fetch

    registry = DataRegistry(config)
    fetch_plan: list[tuple[str, str, str]] = []

    for ds_key, ds_meta in datasets.items():
        ds_source = ds_meta["source"]

        if source_filter and ds_source != source_filter:
            continue
        if dataset_filter and ds_key != dataset_filter:
            continue

        is_cross_border = ds_meta.get("cross_border", False)

        if ds_source == "entsoe" and is_cross_border:
            for area_from, area_to in config.get("cross_border_pairs", []):
                border_label = f"{area_from}-{area_to}".replace("/", "_")

                if area_filter and area_filter not in (area_from, area_to, border_label):
                    continue

                needs_fetch, reason = ensure_raw_fetch_needed(
                    registry=registry,
                    dataset_key=ds_key,
                    area=border_label,
                    start=start_ts,
                    end=end_ts,
                )
                if needs_fetch:
                    fetch_plan.append((ds_key, border_label, reason))

        elif ds_source == "entsoe":
            for area in config.get("areas", []):
                if area_filter and area != area_filter:
                    continue

                needs_fetch, reason = ensure_raw_fetch_needed(
                    registry=registry,
                    dataset_key=ds_key,
                    area=area,
                    start=start_ts,
                    end=end_ts,
                )
                if needs_fetch:
                    fetch_plan.append((ds_key, area, reason))

        elif ds_source == "energidataservice":
            fixed_areas = ds_meta.get("areas")
            areas = fixed_areas if fixed_areas else ["ALL"]

            for area in areas:
                if area_filter and area != "ALL" and area != area_filter:
                    continue

                label = area if area != "ALL" else "ALL"

                # For ALL-style EDS datasets, keep first version simple:
                # fetch them whenever requested, because the result may later be split by PriceArea.
                if label == "ALL":
                    fetch_plan.append((ds_key, label, "EDS dataset fetched as ALL"))
                    continue

                needs_fetch, reason = ensure_raw_fetch_needed(
                    registry=registry,
                    dataset_key=ds_key,
                    area=label,
                    start=start_ts,
                    end=end_ts,
                )
                if needs_fetch:
                    fetch_plan.append((ds_key, label, reason))

        else:
            if logger:
                logger.warning("Unknown source '%s' for dataset '%s'", ds_source, ds_key)

    if not fetch_plan:
        if logger:
            logger.info("All matching raw files already cover the requested range.")
        return

    if logger:
        logger.info("Fetch required for %d dataset/area combinations.", len(fetch_plan))
        for ds_key, area, reason in fetch_plan:
            logger.info("  - %s / %s (%s)", ds_key, area, reason)

    # First version: if anything in the request needs fetching, run the normal fetch executor
    # for the requested scope. This is simple and already avoids many unnecessary fetches.
    run_fetch(
        config=config,
        datasets=datasets,
        raw_dir=raw_dir,
        start_ts=start_ts,
        end_ts=end_ts,
        source_filter=source_filter,
        dataset_filter=dataset_filter,
        area_filter=area_filter,
    )

    if logger:
        logger.info("Fetch workflow complete.")

# ------------------------------------------------------------------
# Export workflow
# ------------------------------------------------------------------

def run_export_workflow(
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
    # Broad export: export whatever exists.
    if dataset_filter and area_filter:
        registry = DataRegistry(config)
        resolutions = [resolution_filter] if resolution_filter else ["hourly", "quarterly"]
        for resolution in resolutions:
            ensure_aligned_available(
                registry=registry,
                dataset_key=dataset_filter,
                area=area_filter,
                resolution=resolution,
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


# ------------------------------------------------------------------
# Align workflow
# ------------------------------------------------------------------

def _needs_alignment(
    registry: DataRegistry,
    dataset_key: str,
    area: str,
    resolution: str,
) -> tuple[bool, str]:
    raw_path = registry.find_raw_file(dataset_key, area)
    if raw_path is None:
        return False, "no raw data"

    aligned_path = registry.find_aligned_file(dataset_key, area, resolution)
    if aligned_path is None:
        return True, "missing aligned file"

    try:
        raw_mtime = raw_path.stat().st_mtime
        aligned_mtime = aligned_path.stat().st_mtime
    except Exception:
        return True, "could not compare file timestamps"

    if aligned_mtime < raw_mtime:
        return True, "aligned file is older than raw file"

    return False, "already up to date"


def _collect_alignment_work(
    config: dict,
    dataset_filter: str | None,
    area_filter: str | None,
) -> list[dict[str, str]]:
    registry = DataRegistry(config)
    work_items: list[dict[str, str]] = []

    for raw_path in registry.list_raw_files():
        info = parse_parquet_filename(raw_path)
        if info is None:
            continue

        dataset_key = info["dataset_key"]
        area = info["area"]

        if not raw_file_matches_request(dataset_key, area, dataset_filter, area_filter):
            continue

        needs_hourly, reason_hourly = _needs_alignment(registry, dataset_key, area, "hourly")
        needs_quarterly, reason_quarterly = _needs_alignment(registry, dataset_key, area, "quarterly")

        if needs_hourly or needs_quarterly:
            work_items.append(
                {
                    "dataset_key": dataset_key,
                    "area": area,
                    "reason": ", ".join(
                        reason
                        for needed, reason in [
                            (needs_hourly, f"hourly: {reason_hourly}"),
                            (needs_quarterly, f"quarterly: {reason_quarterly}"),
                        ]
                        if needed
                    ),
                }
            )

    return work_items


def run_align_workflow(
    config: dict,
    datasets: dict,
    source_filter: str | None = None,
    dataset_filter: str | None = None,
    area_filter: str | None = None,
    logger=None,
) -> None:
    registry = DataRegistry(config)

    matching_raw_files = []
    for path in registry.list_raw_files():
        info = parse_parquet_filename(path)
        if info is None:
            continue
        if raw_file_matches_request(info["dataset_key"], info["area"], dataset_filter, area_filter):
            matching_raw_files.append(path)

    if not matching_raw_files:
        msg = "No matching raw data found"
        details = []
        if dataset_filter:
            details.append(f"dataset={dataset_filter}")
        if area_filter:
            details.append(f"area={area_filter}")
        if details:
            msg += f" for {', '.join(details)}"
        msg += ". Run fetch first."
        raise ValueError(msg)

    work_items = _collect_alignment_work(config, dataset_filter, area_filter)

    if not work_items:
        if logger:
            logger.info("All matching aligned files are already up to date.")
        return

    if logger:
        logger.info("Alignment required for %d dataset/area combinations.", len(work_items))
        for item in work_items:
            logger.info("  - %s / %s (%s)", item["dataset_key"], item["area"], item["reason"])

    run_alignment(
        config=config,
        datasets=datasets,
        source_filter=source_filter,
        dataset_filter=dataset_filter,
        area_filter=area_filter,
    )

    if logger:
        logger.info("Running derivations after alignment...")

    run_derivations(config, datasets)

    if logger:
        logger.info("Alignment workflow complete.")