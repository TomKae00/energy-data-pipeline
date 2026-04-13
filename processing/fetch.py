"""Fetch raw data from configured sources and store as parquet."""

from pathlib import Path

import pandas as pd

from utils.io import parquet_path, upsert_parquet
from utils.logging import get_logger


def run_fetch(
    config: dict,
    datasets: dict,
    raw_dir: Path,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    source_filter: str | None = None,
    dataset_filter: str | None = None,
    area_filter: str | None = None,
) -> None:
    """Execute fetch across sources, datasets, and areas."""
    logger = get_logger("energy_data.fetch")

    for ds_key, ds_meta in datasets.items():
        ds_source = ds_meta["source"]

        if source_filter and ds_source != source_filter:
            continue
        if dataset_filter and ds_key != dataset_filter:
            continue

        if ds_source == "entsoe":
            fetch_entsoe_dataset(
                config=config,
                ds_key=ds_key,
                ds_meta=ds_meta,
                raw_dir=raw_dir,
                start_ts=start_ts,
                end_ts=end_ts,
                area_filter=area_filter,
            )
        elif ds_source == "energidataservice":
            fetch_energidataservice_dataset(
                config=config,
                ds_key=ds_key,
                ds_meta=ds_meta,
                raw_dir=raw_dir,
                start_ts=start_ts,
                end_ts=end_ts,
                area_filter=area_filter,
            )
        else:
            logger.warning("Unknown source '%s' for dataset '%s'", ds_source, ds_key)


def fetch_entsoe_dataset(
    config: dict,
    ds_key: str,
    ds_meta: dict,
    raw_dir: Path,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    area_filter: str | None = None,
) -> None:
    """Fetch a single ENTSO-E dataset for all configured areas."""
    from sources.entsoe import fetch as entsoe_fetch

    logger = get_logger("energy_data.fetch.entsoe")
    is_cross_border = ds_meta.get("cross_border", False)

    if is_cross_border:
        pairs = config.get("cross_border_pairs", [])
        for area_from, area_to in pairs:
            border_label = f"{area_from}-{area_to}".replace("/", "_")

            if area_filter and area_filter not in (area_from, area_to, border_label):
                continue

            logger.info("Fetching %s: %s -> %s", ds_key, area_from, area_to)

            try:
                df = entsoe_fetch(
                    config,
                    ds_key,
                    ds_meta,
                    start_ts,
                    end_ts,
                    area_from=area_from,
                    area_to=area_to,
                )
                if df is not None and not df.empty:
                    path = parquet_path(raw_dir, "entsoe", ds_key, border_label)
                    upsert_parquet(df, path)
                    logger.info("  -> %d rows stored", len(df))
                else:
                    logger.info("  -> no data returned")
            except Exception as exc:
                logger.error("  -> failed: %s", exc)
    else:
        for area in config.get("areas", []):
            if area_filter and area != area_filter:
                continue

            logger.info("Fetching %s: %s", ds_key, area)

            try:
                df = entsoe_fetch(config, ds_key, ds_meta, start_ts, end_ts, area=area)
                if df is not None and not df.empty:
                    path = parquet_path(raw_dir, "entsoe", ds_key, area)
                    upsert_parquet(df, path)
                    logger.info("  -> %d rows stored", len(df))
                else:
                    logger.info("  -> no data returned")
            except Exception as exc:
                logger.error("  -> failed: %s", exc)


def fetch_energidataservice_dataset(
    config: dict,
    ds_key: str,
    ds_meta: dict,
    raw_dir: Path,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    area_filter: str | None = None,
) -> None:
    """Fetch a single Energidataservice.dk dataset."""
    from sources.energidataservice import fetch as eds_fetch

    logger = get_logger("energy_data.fetch.eds")

    fixed_areas = ds_meta.get("areas")
    areas = fixed_areas if fixed_areas else ["ALL"]

    for area in areas:
        if area_filter and area != "ALL" and area != area_filter:
            continue

        label = area if area != "ALL" else "ALL"
        logger.info("Fetching %s: %s", ds_key, label)

        try:
            df = eds_fetch(config, ds_key, ds_meta, start_ts, end_ts)
            if df is not None and not df.empty:
                if "PriceArea" in df.columns and area == "ALL":
                    for grp_area, grp_df in df.groupby("PriceArea"):
                        if area_filter and grp_area != area_filter:
                            continue

                        grp_df = grp_df.drop(columns=["PriceArea"], errors="ignore")
                        path = parquet_path(raw_dir, "energidataservice", ds_key, str(grp_area))
                        upsert_parquet(grp_df, path)
                        logger.info("  -> %s: %d rows stored", grp_area, len(grp_df))
                else:
                    path = parquet_path(raw_dir, "energidataservice", ds_key, label)
                    upsert_parquet(df, path)
                    logger.info("  -> %d rows stored", len(df))
            else:
                logger.info("  -> no data returned")
        except Exception as exc:
            logger.error("  -> failed: %s", exc)