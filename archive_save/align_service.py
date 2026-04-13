"""Align service — decide what needs alignment and run processing steps."""

from pathlib import Path

from processing.align import run_alignment
from processing.derive import run_derivations
from storage.registry import DataRegistry


def _raw_file_matches_request(
    path: Path,
    dataset_filter: str | None,
    area_filter: str | None,
) -> bool:
    """Check whether a raw file matches the requested dataset/area filters."""
    from utils.io import parse_parquet_filename

    info = parse_parquet_filename(path)
    if info is None:
        return False

    if dataset_filter and info["dataset_key"] != dataset_filter:
        return False
    if area_filter and info["area"] != area_filter:
        return False

    return True


def _needs_alignment(
    registry: DataRegistry,
    dataset_key: str,
    area: str,
    resolution: str,
) -> tuple[bool, str]:
    """
    Check whether a raw dataset/area needs alignment for a given resolution.

    Returns:
        (needs_alignment, reason)
    """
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
    """Collect dataset/area combinations that need alignment."""
    from utils.io import parse_parquet_filename

    registry = DataRegistry(config)
    work_items: list[dict[str, str]] = []

    for raw_path in registry.list_raw_files():
        if not _raw_file_matches_request(raw_path, dataset_filter, area_filter):
            continue

        info = parse_parquet_filename(raw_path)
        if info is None:
            continue

        dataset_key = info["dataset_key"]
        area = info["area"]

        needs_hourly, reason_hourly = _needs_alignment(
            registry=registry,
            dataset_key=dataset_key,
            area=area,
            resolution="hourly",
        )
        needs_quarterly, reason_quarterly = _needs_alignment(
            registry=registry,
            dataset_key=dataset_key,
            area=area,
            resolution="quarterly",
        )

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


def run_align_service(
    config: dict,
    datasets: dict,
    source_filter: str | None = None,
    dataset_filter: str | None = None,
    area_filter: str | None = None,
    logger=None,
) -> None:
    """
    Run alignment and derivation only when needed.

    Current policy:
    - if matching raw data is missing entirely, alignment is skipped
    - if matching aligned files are missing or stale, run alignment
    - if any alignment was needed, run derivations afterward
    """
    registry = DataRegistry(config)

    matching_raw_files = [
        path
        for path in registry.list_raw_files()
        if _raw_file_matches_request(path, dataset_filter, area_filter)
    ]

    if not matching_raw_files:
        msg = "No matching raw data found"
        if dataset_filter or area_filter:
            details = []
            if dataset_filter:
                details.append(f"dataset={dataset_filter}")
            if area_filter:
                details.append(f"area={area_filter}")
            msg += f" for {' ,'.join(details)}"
        msg += ". Run fetch first."
        raise ValueError(msg)

    work_items = _collect_alignment_work(
        config=config,
        dataset_filter=dataset_filter,
        area_filter=area_filter,
    )

    if not work_items:
        if logger:
            logger.info("All matching aligned files are already up to date.")
        return

    if logger:
        logger.info("Alignment required for %d dataset/area combinations.", len(work_items))
        for item in work_items:
            logger.info(
                "  - %s / %s (%s)",
                item["dataset_key"],
                item["area"],
                item["reason"],
            )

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
        logger.info("Alignment service complete.")