"""Plotting utilities — professional matplotlib charts for energy data."""

import logging
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from utils.io import list_parquet_files, parse_parquet_filename, read_parquet

logger = logging.getLogger("energy_data.plot")

# ---------------------------------------------------------------------------
# Custom style
# ---------------------------------------------------------------------------

STYLE = {
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.edgecolor": "#cccccc",
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "grid.color": "#e8e8e8",
    "grid.linewidth": 0.5,
    "font.size": 10,
    "axes.titlesize": 13,
    "axes.labelsize": 11,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 9,
    "figure.figsize": (14, 6),
    "lines.linewidth": 1.2,
}


def _apply_style() -> None:
    plt.rcParams.update(STYLE)


def _save_and_show(fig: plt.Figure, plots_dir: Path, name: str, show: bool) -> None:
    """Save figure as PNG and optionally show."""
    plots_dir.mkdir(parents=True, exist_ok=True)
    path = plots_dir / f"{name}.png"
    fig.savefig(path, dpi=150, bbox_inches="tight")
    logger.info("Saved plot: %s", path)
    if show:
        plt.show()
    plt.close(fig)


def _load_aligned(
    aligned_dir: Path,
    resolution: str,
    dataset_key: str,
    area: str,
) -> pd.DataFrame:
    """Load an aligned Parquet file."""
    res_dir = aligned_dir / resolution
    for pq_path in list_parquet_files(res_dir):
        info = parse_parquet_filename(pq_path)
        if info and info["dataset_key"] == dataset_key and info["area"] == area:
            return read_parquet(pq_path)

    raise FileNotFoundError(
        f"No aligned parquet file found for dataset '{dataset_key}', "
        f"area '{area}', resolution '{resolution}'."
    )


def _to_display_tz(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Convert index to display timezone."""
    tz = config.get("display_timezone", "Europe/Copenhagen")
    out = df.copy()
    if out.index.tz is not None:
        out.index = out.index.tz_convert(tz)
    return out


def _load_aligned_slice(
    aligned_dir: Path,
    resolution: str,
    dataset_key: str,
    area: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    config: dict,
) -> pd.DataFrame:
    """Load aligned data, slice by time range, and convert to display timezone."""
    df = _load_aligned(aligned_dir, resolution, dataset_key, area)
    df = df.loc[start:end]
    df = _to_display_tz(df, config)
    return df


def _get_value_column(df: pd.DataFrame, preferred: str) -> str:
    """Return preferred value column if present, otherwise first column."""
    if preferred in df.columns:
        return preferred
    if len(df.columns) == 0:
        raise ValueError("DataFrame has no columns to plot.")
    return df.columns[0]


# ---------------------------------------------------------------------------
# Chart functions
# ---------------------------------------------------------------------------

def plot_price_timeseries(
    areas: list[str],
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Line chart of spot prices for one or more areas."""
    _apply_style()
    fig, ax = plt.subplots()

    for area in areas:
        df = _load_aligned_slice(
            aligned_dir=aligned_dir,
            resolution=resolution,
            dataset_key="DayAheadPrices",
            area=area,
            start=start,
            end=end,
            config=config,
        )

        if df.empty:
            plt.close(fig)
            raise ValueError(
                f"No price data available for {area} between {start.date()} and {end.date()}."
            )

        col = _get_value_column(df, "price")
        ax.plot(df.index, df[col], label=area, alpha=0.85)

    ax.set_title("Day-Ahead Spot Prices")
    ax.set_ylabel("EUR/MWh")
    ax.legend()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    fig.autofmt_xdate()

    name = (
        f"price_timeseries_{'_'.join(areas)}_"
        f"{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
    )
    _save_and_show(fig, plots_dir, name, show)


def plot_price_comparison(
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
    """Overlay price comparison of two areas."""
    _apply_style()
    fig, ax = plt.subplots()

    for area, color in [(area1, "#1f77b4"), (area2, "#ff7f0e")]:
        df = _load_aligned_slice(
            aligned_dir=aligned_dir,
            resolution=resolution,
            dataset_key="DayAheadPrices",
            area=area,
            start=start,
            end=end,
            config=config,
        )

        if df.empty:
            plt.close(fig)
            raise ValueError(
                f"No price data available for {area} between {start.date()} and {end.date()}."
            )

        col = _get_value_column(df, "price")
        ax.plot(df.index, df[col], label=area, color=color, alpha=0.8)

    ax.set_title(f"Price Comparison: {area1} vs {area2}")
    ax.set_ylabel("EUR/MWh")
    ax.legend()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    fig.autofmt_xdate()

    name = (
        f"price_comparison_{area1}_{area2}_"
        f"{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
    )
    _save_and_show(fig, plots_dir, name, show)


def plot_flow(
    border: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Line chart of cross-border physical flow."""
    _apply_style()

    df = _load_aligned_slice(
        aligned_dir=aligned_dir,
        resolution=resolution,
        dataset_key="CrossBorderPhysicalFlows",
        area=border,
        start=start,
        end=end,
        config=config,
    )

    if df.empty:
        raise ValueError(
            f"No flow data available for {border} between {start.date()} and {end.date()}."
        )

    fig, ax = plt.subplots()
    col = _get_value_column(df, "value")
    ax.plot(df.index, df[col], color="#2ca02c", alpha=0.8)
    ax.axhline(y=0, color="#999999", linewidth=0.8, linestyle="--")
    ax.set_title(f"Cross-Border Physical Flow: {border}")
    ax.set_ylabel("MW")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    fig.autofmt_xdate()

    name = f"flow_{border}_{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
    _save_and_show(fig, plots_dir, name, show)


def plot_genmix(
    area: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Stacked area chart of generation mix."""
    _apply_style()

    df = _load_aligned_slice(
        aligned_dir=aligned_dir,
        resolution=resolution,
        dataset_key="ActualGenerationPerType",
        area=area,
        start=start,
        end=end,
        config=config,
    )

    if df.empty:
        raise ValueError(
            f"No generation data available for {area} between {start.date()} and {end.date()}."
        )

    numeric = df.select_dtypes("number")
    if numeric.empty:
        raise ValueError(
            f"Generation data for area '{area}' contains no numeric columns to plot."
        )

    col_order = numeric.sum().sort_values(ascending=False).index
    numeric = numeric[col_order]

    fig, ax = plt.subplots(figsize=(14, 7))
    ax.stackplot(
        numeric.index,
        [numeric[col].values for col in numeric.columns],
        labels=numeric.columns,
        alpha=0.85,
    )
    ax.set_title(f"Generation Mix: {area}")
    ax.set_ylabel("MW")
    ax.legend(loc="upper left", ncol=3, fontsize=8)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    fig.autofmt_xdate()

    name = f"genmix_{area}_{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
    _save_and_show(fig, plots_dir, name, show)


def plot_price_duration(
    area: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Price duration curve — sorted price, x-axis = hours."""
    _apply_style()

    df = _load_aligned_slice(
        aligned_dir=aligned_dir,
        resolution=resolution,
        dataset_key="DayAheadPrices",
        area=area,
        start=start,
        end=end,
        config=config,
    )

    if df.empty:
        raise ValueError(
            f"No price data available for {area} between {start.date()} and {end.date()}."
        )

    col = _get_value_column(df, "price")
    sorted_prices = df[col].dropna().sort_values(ascending=False).values

    if len(sorted_prices) == 0:
        raise ValueError(
            f"Price data for area '{area}' contains no non-null values "
            f"between {start.date()} and {end.date()}."
        )

    fig, ax = plt.subplots()
    ax.plot(range(len(sorted_prices)), sorted_prices, color="#d62728", alpha=0.8)
    ax.set_title(f"Price Duration Curve: {area}")
    ax.set_xlabel("Hours")
    ax.set_ylabel("EUR/MWh")
    ax.set_xlim(0, len(sorted_prices))

    name = f"price_duration_{area}_{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
    _save_and_show(fig, plots_dir, name, show)


def plot_price_heatmap(
    area: str,
    config: dict,
    aligned_dir: Path,
    plots_dir: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    resolution: str = "hourly",
    show: bool = False,
) -> None:
    """Hour-of-day vs week heatmap of prices."""
    _apply_style()

    df = _load_aligned_slice(
        aligned_dir=aligned_dir,
        resolution=resolution,
        dataset_key="DayAheadPrices",
        area=area,
        start=start,
        end=end,
        config=config,
    )

    if df.empty:
        raise ValueError(
            f"No price data available for {area} between {start.date()} and {end.date()}."
        )

    col = _get_value_column(df, "price")
    df = df[[col]].copy()
    df["hour"] = df.index.hour
    df["week"] = df.index.isocalendar().week.values
    df["year_week"] = df.index.strftime("%Y-W%V")

    pivot = df.pivot_table(index="hour", columns="year_week", values=col, aggfunc="mean")
    pivot = pivot.sort_index(axis=1)

    if pivot.empty:
        raise ValueError(
            f"No heatmap data available for area '{area}' "
            f"between {start.date()} and {end.date()}."
        )

    fig, ax = plt.subplots(figsize=(max(14, len(pivot.columns) * 0.3), 7))
    im = ax.pcolormesh(
        np.arange(pivot.shape[1] + 1),
        np.arange(pivot.shape[0] + 1),
        pivot.values,
        cmap="RdYlGn_r",
        shading="flat",
    )
    ax.set_yticks(np.arange(0.5, 24, 1))
    ax.set_yticklabels([str(h) for h in range(24)])
    ax.set_ylabel("Hour of Day")
    ax.set_xlabel("Week")
    ax.set_title(f"Price Heatmap: {area}")

    n_labels = min(20, pivot.shape[1])
    step = max(1, pivot.shape[1] // n_labels)
    tick_positions = list(range(0, pivot.shape[1], step))
    ax.set_xticks([p + 0.5 for p in tick_positions])
    ax.set_xticklabels([pivot.columns[p] for p in tick_positions], rotation=45, ha="right")

    fig.colorbar(im, ax=ax, label="EUR/MWh")

    name = f"price_heatmap_{area}_{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
    _save_and_show(fig, plots_dir, name, show)