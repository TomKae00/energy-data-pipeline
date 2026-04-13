"""Energy Data Pipeline — CLI entry point."""

from pathlib import Path

import click
import pandas as pd

from storage.cache import (
    clean_named_directories,
    existing_named_directories,
    format_cleanup_targets,
)
from storage.paths import get_cache_dirs
from utils.config import load_config, load_datasets
from utils.io import (
    list_parquet_files,
    parse_parquet_filename,
)
from utils.logging import get_logger, setup_logging
from utils.time import parse_date


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable debug logging.")
def cli(verbose: bool) -> None:
    """European energy data pipeline — fetch, align, export, and plot."""
    setup_logging(verbose=verbose)


# -----------------------------------------------------------------------
# list-datasets
# -----------------------------------------------------------------------

@cli.command("list-datasets")
@click.option("--category", "-c", default=None, help="Filter by category (e.g. prices, balancing).")
def list_datasets_cmd(category: str | None) -> None:
    """List all registered datasets."""
    config = load_config()
    datasets = load_datasets()
    raw_dir = config["directories"]["raw"]

    rows: list[dict] = []
    for key, meta in datasets.items():
        if category and meta.get("category") != category:
            continue

        has_data = any(
            parse_parquet_filename(p)
            and parse_parquet_filename(p)["dataset_key"] == key
            for p in list_parquet_files(raw_dir)
        )

        rows.append(
            {
                "dataset": key,
                "source": meta["source"],
                "category": meta.get("category", ""),
                "resolution": meta.get("resolution", ""),
                "description": meta.get("description", ""),
                "has_data": "yes" if has_data else "no",
            }
        )

    if not rows:
        click.echo("No datasets found.")
        return

    header = f"{'Dataset':<35} {'Source':<18} {'Category':<12} {'Res':<8} {'Data?':<6} Description"
    click.echo(header)
    click.echo("-" * len(header))

    for row in rows:
        click.echo(
            f"{row['dataset']:<35} {row['source']:<18} {row['category']:<12} "
            f"{row['resolution']:<8} {row['has_data']:<6} {row['description']}"
        )


# -----------------------------------------------------------------------
# fetch
# -----------------------------------------------------------------------

@cli.command()
@click.option("--start", "-s", default=None, help="Start date (YYYY-MM-DD). Defaults to config.")
@click.option("--end", "-e", default=None, help="End date (YYYY-MM-DD). Defaults to today.")
@click.option("--source", default=None, help="Only fetch from this source (entsoe / energidataservice).")
@click.option("--dataset", "-d", default=None, help="Only fetch this dataset key.")
@click.option("--area", "-a", default=None, help="Only fetch this area.")
def fetch(
    start: str | None,
    end: str | None,
    source: str | None,
    dataset: str | None,
    area: str | None,
) -> None:
    """Fetch data from configured sources."""
    from services.workflow import run_fetch_workflow

    logger = get_logger("energy_data.fetch")
    config = load_config()
    datasets = load_datasets()
    raw_dir = Path(config["directories"]["raw"])

    start_ts = parse_date(start) if start else parse_date(config["default_start_date"])
    end_ts = parse_date(end) if end else pd.Timestamp.now("UTC").normalize()

    logger.info("Fetching data from %s to %s", start_ts.date(), end_ts.date())

    run_fetch_workflow(
        config=config,
        datasets=datasets,
        raw_dir=raw_dir,
        start_ts=start_ts,
        end_ts=end_ts,
        source_filter=source,
        dataset_filter=dataset,
        area_filter=area,
        logger=logger,
    )


# -----------------------------------------------------------------------
# update
# -----------------------------------------------------------------------

@cli.command()
@click.option("--source", default=None, help="Only update from this source.")
@click.option("--dataset", "-d", default=None, help="Only update this dataset key.")
@click.option("--area", "-a", default=None, help="Only update this area.")
def update(source: str | None, dataset: str | None, area: str | None) -> None:
    """Incremental update — fetch last N days (lookback window) and merge."""
    from services.workflow import run_fetch_workflow

    logger = get_logger("energy_data.update")
    config = load_config()
    datasets = load_datasets()
    raw_dir = Path(config["directories"]["raw"])

    lookback = config.get("update_lookback_days", 35)
    end_ts = pd.Timestamp.now("UTC").normalize()
    start_ts = end_ts - pd.Timedelta(days=lookback)

    logger.info(
        "Updating data: lookback %d days (%s to %s)",
        lookback,
        start_ts.date(),
        end_ts.date(),
    )

    run_fetch_workflow(
        config=config,
        datasets=datasets,
        raw_dir=raw_dir,
        start_ts=start_ts,
        end_ts=end_ts,
        source_filter=source,
        dataset_filter=dataset,
        area_filter=area,
        logger=logger,
    )

# -----------------------------------------------------------------------
# align
# -----------------------------------------------------------------------

@cli.command()
@click.option("--source", default=None, help="Only align this source.")
@click.option("--dataset", "-d", default=None, help="Only align this dataset.")
@click.option("--area", "-a", default=None, help="Only align this area.")
def align(source: str | None, dataset: str | None, area: str | None) -> None:
    """Align raw data to standard time resolutions and compute derived series."""
    from services.workflow import run_align_workflow

    logger = get_logger("energy_data.align")
    config = load_config()
    datasets = load_datasets()

    run_align_workflow(
        config=config,
        datasets=datasets,
        source_filter=source,
        dataset_filter=dataset,
        area_filter=area,
        logger=logger,
    )


# -----------------------------------------------------------------------
# export
# -----------------------------------------------------------------------

@cli.command()
@click.option("--source", default=None, help="Only export this source.")
@click.option("--dataset", "-d", default=None, help="Only export this dataset.")
@click.option("--area", "-a", default=None, help="Only export this area.")
@click.option("--resolution", "-r", default=None, help="Only export this resolution (hourly/quarterly).")
@click.option("--start", "-s", default=None, help="Export start date.")
@click.option("--end", "-e", default=None, help="Export end date.")
@click.option("--output-dir", default=None, help="Override export directory.")
def export(
    source: str | None,
    dataset: str | None,
    area: str | None,
    resolution: str | None,
    start: str | None,
    end: str | None,
    output_dir: str | None,
) -> None:
    """Export aligned data as Excel-friendly CSVs."""
    from services.workflow import run_export_workflow

    logger = get_logger("energy_data.export")
    config = load_config()
    datasets = load_datasets()

    export_dir = Path(output_dir) if output_dir else Path(config["export_dir"])
    start_ts = parse_date(start) if start else None
    end_ts = parse_date(end) if end else None

    logger.info("Exporting to %s", export_dir)
    run_export_workflow(
        config=config,
        datasets=datasets,
        export_dir=export_dir,
        source_filter=source,
        dataset_filter=dataset,
        area_filter=area,
        resolution_filter=resolution,
        start=start_ts,
        end=end_ts,
    )
    logger.info("Export complete.")


# -----------------------------------------------------------------------
# plot
# -----------------------------------------------------------------------

@cli.command()
@click.option("--price-timeseries", multiple=True, help="Areas for price time series plot.")
@click.option("--price-comparison", nargs=2, default=None, help="Two areas for price comparison.")
@click.option("--flow", default=None, help="Border for flow plot (e.g. DK1-DE_LU).")
@click.option("--genmix", default=None, help="Area for generation mix plot.")
@click.option("--price-duration", default=None, help="Area for price duration curve.")
@click.option("--price-heatmap", default=None, help="Area for price heatmap.")
@click.option("--start", "-s", default=None, help="Start date.")
@click.option("--end", "-e", default=None, help="End date.")
@click.option("--resolution", "-r", default="hourly", help="Resolution: hourly or quarterly.")
@click.option("--show", is_flag=True, help="Display plot interactively.")
def plot(
    price_timeseries: tuple,
    price_comparison: tuple | None,
    flow: str | None,
    genmix: str | None,
    price_duration: str | None,
    price_heatmap: str | None,
    start: str | None,
    end: str | None,
    resolution: str,
    show: bool,
) -> None:
    """Generate plots from aligned/derived data."""
    from services.workflow import (
        run_flow_plot,
        run_genmix_plot,
        run_price_comparison_plot,
        run_price_duration_plot,
        run_price_heatmap_plot,
        run_price_timeseries_plot,
    )

    logger = get_logger("energy_data.plot")
    config = load_config()
    start_ts = parse_date(start) if start else pd.Timestamp.now("UTC").normalize() - pd.DateOffset(years=1)
    end_ts = parse_date(end) if end else pd.Timestamp.now("UTC").normalize()

    if not any([
        price_timeseries,
        price_comparison,
        flow,
        genmix,
        price_duration,
        price_heatmap,
    ]):
        logger.error("No plot option provided. Use --help to see available plot options.")
        return

    if resolution not in {"hourly", "quarterly"}:
        logger.error("Invalid resolution '%s'. Choose 'hourly' or 'quarterly'.", resolution)
        return

    if start_ts >= end_ts:
        logger.error("Start date must be before end date.")
        return

    plots_dir = Path(config["directories"]["plots"])
    aligned_dir = Path(config["directories"]["aligned"])

    kwargs = dict(
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start_ts,
        end=end_ts,
        resolution=resolution,
        show=show,
    )

    had_success = False

    def _run_plot(plot_func, description: str, **plot_kwargs) -> None:
        nonlocal had_success
        try:
            plot_func(**plot_kwargs)
            logger.info("Successfully created %s.", description)
            had_success = True
        except (ValueError, FileNotFoundError) as exc:
            logger.error("Could not create %s: %s", description, exc)

    if price_timeseries:
        _run_plot(
            run_price_timeseries_plot,
            "price time series plot",
            areas=list(price_timeseries),
            **kwargs,
        )

    if price_comparison:
        _run_plot(
            run_price_comparison_plot,
            "price comparison plot",
            area1=price_comparison[0],
            area2=price_comparison[1],
            **kwargs,
        )

    if flow:
        _run_plot(run_flow_plot, "flow plot", border=flow, **kwargs)

    if genmix:
        _run_plot(run_genmix_plot, "generation mix plot", area=genmix, **kwargs)

    if price_duration:
        _run_plot(
            run_price_duration_plot,
            "price duration plot",
            area=price_duration,
            **kwargs,
        )

    if price_heatmap:
        _run_plot(
            run_price_heatmap_plot,
            "price heatmap plot",
            area=price_heatmap,
            **kwargs,
        )

    if not had_success:
        logger.error("No plots were created successfully.")


# -----------------------------------------------------------------------
# clean
# -----------------------------------------------------------------------

@cli.command()
@click.option("--plots", is_flag=True, help="Delete plot files.")
@click.option("--aligned", is_flag=True, help="Delete aligned data.")
@click.option("--derived", is_flag=True, help="Delete derived data.")
@click.option("--all-cache", "all_cache", is_flag=True, help="Delete all cache-like data.")
@click.option("--yes", is_flag=True, help="Skip confirmation prompt.")
def clean(plots: bool, aligned: bool, derived: bool, all_cache: bool, yes: bool) -> None:
    """Clean cache-like data (plots, aligned, derived)."""
    logger = get_logger("energy_data.clean")
    config = load_config()

    if all_cache:
        plots = aligned = derived = True

    if not any([plots, aligned, derived]):
        logger.error("No clean option provided. Use --help to see available options.")
        return

    cache_dirs = get_cache_dirs(config)

    selected_targets: dict[str, Path] = {}
    if plots:
        selected_targets["plots"] = cache_dirs["plots"]
    if aligned:
        selected_targets["aligned"] = cache_dirs["aligned"]
    if derived:
        selected_targets["derived"] = cache_dirs["derived"]

    selected_targets = existing_named_directories(selected_targets)

    if not selected_targets:
        logger.info("Nothing to clean.")
        return

    logger.info("The following will be deleted:")
    for line in format_cleanup_targets(selected_targets):
        logger.info("  - %s", line)

    if not yes:
        confirm = input("Proceed with deletion? [y/N]: ").strip().lower()
        if confirm != "y":
            logger.info("Aborted.")
            return

    clean_named_directories(selected_targets, logger)
    logger.info("Cleanup complete.")


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main() -> None:
    cli()


if __name__ == "__main__":
    main()