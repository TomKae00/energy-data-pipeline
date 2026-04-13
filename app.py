"""Streamlit web app for the Energy Data Pipeline."""

import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from utils.config import load_config, load_datasets
from utils.io import list_parquet_files, parse_parquet_filename
from utils.logging import setup_logging
from utils.time import parse_date

# ---------------------------------------------------------------------------
# Logging capture — collects log messages into session state
# ---------------------------------------------------------------------------


class _StreamlitLogHandler(logging.Handler):
    """Logging handler that appends records to st.session_state."""

    def emit(self, record: logging.LogRecord) -> None:
        msg = self.format(record)
        if "log_messages" not in st.session_state:
            st.session_state["log_messages"] = []
        st.session_state["log_messages"].append(msg)


def _install_log_handler() -> None:
    if "log_handler_installed" not in st.session_state:
        setup_logging(verbose=True)
        handler = _StreamlitLogHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
                                               datefmt="%H:%M:%S"))
        logging.getLogger().addHandler(handler)
        st.session_state["log_handler_installed"] = True


def _clear_logs() -> None:
    st.session_state["log_messages"] = []


def _show_logs() -> None:
    msgs = st.session_state.get("log_messages", [])
    if msgs:
        with st.expander(f"Log output ({len(msgs)} messages)", expanded=True):
            st.code("\n".join(msgs), language="log")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@st.cache_data(ttl=5)
def _load_config_cached() -> dict:
    return load_config()


@st.cache_data(ttl=5)
def _load_datasets_cached() -> dict:
    return load_datasets()


def _raw_file_info(config: dict) -> list[dict]:
    """Gather info about raw parquet files."""
    raw_dir = config["directories"]["raw"]
    rows = []
    for p in list_parquet_files(raw_dir):
        info = parse_parquet_filename(p)
        if info is None:
            continue
        stat = p.stat()
        rows.append({
            "file": p.name,
            "source": info["source"],
            "dataset": info["dataset_key"],
            "area": info["area"],
            "size_kb": round(stat.st_size / 1024, 1),
            "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })
    return rows


def _get_areas(config: dict) -> list[str]:
    return config.get("areas", [])


def _get_sources(datasets: dict) -> list[str]:
    return sorted({m["source"] for m in datasets.values()})


def _get_border_labels(config: dict) -> list[str]:
    pairs = config.get("cross_border_pairs", [])
    labels = []
    for pair in pairs:
        labels.append(f"{pair[0]}-{pair[1]}".replace("/", "_"))
    return labels


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


def page_dashboard() -> None:
    st.header("Dashboard")
    config = _load_config_cached()
    raw_files = _raw_file_info(config)

    col1, col2, col3 = st.columns(3)
    col1.metric("Raw parquet files", len(raw_files))

    aligned_dir = Path(config["directories"]["aligned"])
    hourly_count = len(list_parquet_files(aligned_dir / "hourly"))
    quarterly_count = len(list_parquet_files(aligned_dir / "quarterly"))
    col2.metric("Aligned (hourly)", hourly_count)
    col3.metric("Aligned (quarterly)", quarterly_count)

    if raw_files:
        st.subheader("Raw data files")
        st.dataframe(pd.DataFrame(raw_files), use_container_width=True, hide_index=True)
    else:
        st.info("No raw data files found. Use **Fetch** to download data.")

    st.divider()
    st.subheader("Run full pipeline")
    st.caption("Runs **Update** → **Align** → **Export** in sequence.")
    if st.button("Run Full Pipeline", type="primary"):
        _clear_logs()
        _run_pipeline_full(config)
        _show_logs()


def _run_pipeline_full(config: dict) -> None:
    from cli import _run_fetch
    from processing.align import run_alignment
    from processing.derive import run_derivations
    from processing.export import run_export

    datasets = _load_datasets_cached()
    raw_dir = Path(config["directories"]["raw"])
    lookback = config.get("update_lookback_days", 35)
    end_ts = pd.Timestamp.now("UTC").normalize()
    start_ts = end_ts - pd.Timedelta(days=lookback)
    export_dir = Path(config["export_dir"])

    with st.spinner("Updating data..."):
        _run_fetch(config, datasets, raw_dir, start_ts, end_ts, None, None, None)
    with st.spinner("Aligning..."):
        run_alignment(config, datasets)
        run_derivations(config, datasets)
    with st.spinner("Exporting CSVs..."):
        run_export(config, datasets, export_dir)
    st.success("Pipeline complete!")


# ------- Fetch -------

def page_fetch() -> None:
    st.header("Fetch Data")
    config = _load_config_cached()
    datasets = _load_datasets_cached()

    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("Start date", value=date(2020, 1, 1))
    with col2:
        end_date = st.date_input("End date", value=date.today())

    sources = ["All"] + _get_sources(datasets)
    source = st.selectbox("Source", sources)
    source_val = None if source == "All" else source

    ds_keys = ["All"] + sorted(datasets.keys())
    dataset_key = st.selectbox("Dataset", ds_keys)
    ds_val = None if dataset_key == "All" else dataset_key

    areas = ["All"] + _get_areas(config)
    area = st.selectbox("Area", areas)
    area_val = None if area == "All" else area

    if st.button("Fetch", type="primary"):
        _clear_logs()
        from cli import _run_fetch

        raw_dir = Path(config["directories"]["raw"])
        start_ts = parse_date(start_date.isoformat())
        end_ts = parse_date(end_date.isoformat())

        with st.spinner("Fetching data..."):
            _run_fetch(config, datasets, raw_dir, start_ts, end_ts, source_val, ds_val, area_val)
        st.success("Fetch complete!")
        _show_logs()


# ------- Update -------

def page_update() -> None:
    st.header("Incremental Update")
    config = _load_config_cached()
    datasets = _load_datasets_cached()

    lookback = config.get("update_lookback_days", 35)
    end_ts = pd.Timestamp.now("UTC").normalize()
    start_ts = end_ts - pd.Timedelta(days=lookback)

    st.info(f"Lookback window: **{lookback} days** ({start_ts.date()} → {end_ts.date()})")

    sources = ["All"] + _get_sources(datasets)
    source = st.selectbox("Source", sources, key="upd_source")
    source_val = None if source == "All" else source

    ds_keys = ["All"] + sorted(datasets.keys())
    dataset_key = st.selectbox("Dataset", ds_keys, key="upd_ds")
    ds_val = None if dataset_key == "All" else dataset_key

    areas = ["All"] + _get_areas(config)
    area = st.selectbox("Area", areas, key="upd_area")
    area_val = None if area == "All" else area

    if st.button("Update", type="primary"):
        _clear_logs()
        from cli import _run_fetch

        raw_dir = Path(config["directories"]["raw"])
        with st.spinner("Updating..."):
            _run_fetch(config, datasets, raw_dir, start_ts, end_ts, source_val, ds_val, area_val)
        st.success("Update complete!")
        _show_logs()


# ------- Align -------

def page_align() -> None:
    st.header("Align & Derive")
    config = _load_config_cached()
    datasets = _load_datasets_cached()

    sources = ["All"] + _get_sources(datasets)
    source = st.selectbox("Source", sources, key="aln_source")
    source_val = None if source == "All" else source

    ds_keys = ["All"] + sorted(datasets.keys())
    dataset_key = st.selectbox("Dataset", ds_keys, key="aln_ds")
    ds_val = None if dataset_key == "All" else dataset_key

    areas = ["All"] + _get_areas(config)
    area = st.selectbox("Area", areas, key="aln_area")
    area_val = None if area == "All" else area

    if st.button("Align", type="primary"):
        _clear_logs()
        from processing.align import run_alignment
        from processing.derive import run_derivations

        with st.spinner("Aligning..."):
            run_alignment(config, datasets, source_val, ds_val, area_val)
        with st.spinner("Computing derivations..."):
            run_derivations(config, datasets)
        st.success("Alignment complete!")
        _show_logs()


# ------- Export -------

def page_export() -> None:
    st.header("Export CSVs")
    config = _load_config_cached()
    datasets = _load_datasets_cached()

    sources = ["All"] + _get_sources(datasets)
    source = st.selectbox("Source", sources, key="exp_source")
    source_val = None if source == "All" else source

    ds_keys = ["All"] + sorted(datasets.keys())
    dataset_key = st.selectbox("Dataset", ds_keys, key="exp_ds")
    ds_val = None if dataset_key == "All" else dataset_key

    areas = ["All"] + _get_areas(config)
    area = st.selectbox("Area", areas, key="exp_area")
    area_val = None if area == "All" else area

    resolution = st.selectbox("Resolution", ["All", "hourly", "quarterly"], key="exp_res")
    res_val = None if resolution == "All" else resolution

    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("Start date (optional)", value=None, key="exp_start")
    with col2:
        end_date = st.date_input("End date (optional)", value=None, key="exp_end")

    output_dir = st.text_input("Output directory", value=config["export_dir"])

    if st.button("Export", type="primary"):
        _clear_logs()
        from processing.export import run_export

        export_dir = Path(output_dir) if output_dir else Path(config["export_dir"])
        start_ts = parse_date(start_date.isoformat()) if start_date else None
        end_ts = parse_date(end_date.isoformat()) if end_date else None

        with st.spinner("Exporting..."):
            run_export(config, datasets, export_dir, source_val, ds_val, area_val, res_val, start_ts, end_ts)
        st.success(f"Export complete! Files in `{export_dir}`")
        _show_logs()


# ------- Plots -------

CHART_TYPES = [
    "Price Time Series",
    "Price Comparison",
    "Cross-Border Flow",
    "Generation Mix",
    "Price Duration Curve",
    "Price Heatmap",
]


def page_plots() -> None:
    st.header("Plots")
    config = _load_config_cached()
    areas = _get_areas(config)
    aligned_dir = Path(config["directories"]["aligned"])
    plots_dir = Path(config["directories"]["plots"])

    chart_type = st.selectbox("Chart type", CHART_TYPES)

    col1, col2 = st.columns(2)
    with col1:
        default_start = date.today() - timedelta(days=365)
        start_date = st.date_input("Start", value=default_start, key="plot_start")
    with col2:
        end_date = st.date_input("End", value=date.today(), key="plot_end")

    resolution = st.selectbox("Resolution", ["hourly", "quarterly"], key="plot_res")

    start_ts = parse_date(start_date.isoformat())
    end_ts = parse_date(end_date.isoformat())

    kwargs = dict(
        config=config,
        aligned_dir=aligned_dir,
        plots_dir=plots_dir,
        start=start_ts,
        end=end_ts,
        resolution=resolution,
        show=False,
    )

    generate = False

    if chart_type == "Price Time Series":
        selected_areas = st.multiselect("Areas", areas, default=areas[:2] if len(areas) >= 2 else areas)
        if st.button("Generate", type="primary") and selected_areas:
            from plotting.charts import plot_price_timeseries
            _clear_logs()
            with st.spinner("Generating..."):
                plot_price_timeseries(areas=selected_areas, **kwargs)
            name = f"price_timeseries_{'_'.join(selected_areas)}_{start_ts.strftime('%Y%m%d')}_{end_ts.strftime('%Y%m%d')}.png"
            generate = True

    elif chart_type == "Price Comparison":
        c1, c2 = st.columns(2)
        with c1:
            area1 = st.selectbox("Area 1", areas, key="pc_a1")
        with c2:
            area2 = st.selectbox("Area 2", areas, index=min(1, len(areas) - 1), key="pc_a2")
        if st.button("Generate", type="primary"):
            from plotting.charts import plot_price_comparison
            _clear_logs()
            with st.spinner("Generating..."):
                plot_price_comparison(area1=area1, area2=area2, **kwargs)
            name = f"price_comparison_{area1}_{area2}_{start_ts.strftime('%Y%m%d')}_{end_ts.strftime('%Y%m%d')}.png"
            generate = True

    elif chart_type == "Cross-Border Flow":
        borders = _get_border_labels(config)
        border = st.selectbox("Border", borders)
        if st.button("Generate", type="primary") and border:
            from plotting.charts import plot_flow
            _clear_logs()
            with st.spinner("Generating..."):
                plot_flow(border=border, **kwargs)
            name = f"flow_{border}_{start_ts.strftime('%Y%m%d')}_{end_ts.strftime('%Y%m%d')}.png"
            generate = True

    elif chart_type == "Generation Mix":
        area = st.selectbox("Area", areas, key="gm_area")
        if st.button("Generate", type="primary"):
            from plotting.charts import plot_genmix
            _clear_logs()
            with st.spinner("Generating..."):
                plot_genmix(area=area, **kwargs)
            name = f"genmix_{area}_{start_ts.strftime('%Y%m%d')}_{end_ts.strftime('%Y%m%d')}.png"
            generate = True

    elif chart_type == "Price Duration Curve":
        area = st.selectbox("Area", areas, key="pd_area")
        if st.button("Generate", type="primary"):
            from plotting.charts import plot_price_duration
            _clear_logs()
            with st.spinner("Generating..."):
                plot_price_duration(area=area, **kwargs)
            name = f"price_duration_{area}_{start_ts.strftime('%Y%m%d')}_{end_ts.strftime('%Y%m%d')}.png"
            generate = True

    elif chart_type == "Price Heatmap":
        area = st.selectbox("Area", areas, key="ph_area")
        if st.button("Generate", type="primary"):
            from plotting.charts import plot_price_heatmap
            _clear_logs()
            with st.spinner("Generating..."):
                plot_price_heatmap(area=area, **kwargs)
            name = f"price_heatmap_{area}_{start_ts.strftime('%Y%m%d')}_{end_ts.strftime('%Y%m%d')}.png"
            generate = True

    if generate:
        img_path = plots_dir / name
        if img_path.exists():
            st.image(str(img_path), use_container_width=True)
        else:
            st.warning("No chart generated — check that aligned data exists for the selection.")
        _show_logs()


# ------- Datasets -------

def page_datasets() -> None:
    st.header("Dataset Registry")
    config = _load_config_cached()
    datasets = _load_datasets_cached()
    raw_dir = config["directories"]["raw"]

    raw_files = list_parquet_files(raw_dir)
    raw_ds_keys = set()
    for p in raw_files:
        info = parse_parquet_filename(p)
        if info:
            raw_ds_keys.add(info["dataset_key"])

    rows = []
    for key, meta in datasets.items():
        rows.append({
            "dataset": key,
            "source": meta["source"],
            "category": meta.get("category", ""),
            "resolution": meta.get("resolution", ""),
            "description": meta.get("description", ""),
            "has_data": "yes" if key in raw_ds_keys else "no",
        })

    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# Sidebar & main
# ---------------------------------------------------------------------------

PAGES = {
    "Dashboard": page_dashboard,
    "Fetch": page_fetch,
    "Update": page_update,
    "Align": page_align,
    "Export": page_export,
    "Plots": page_plots,
    "Datasets": page_datasets,
}


def main() -> None:
    st.set_page_config(page_title="Energy Data Pipeline", page_icon="⚡", layout="wide")
    _install_log_handler()

    config = _load_config_cached()

    with st.sidebar:
        st.title("Energy Data Pipeline")
        page = st.radio("Navigate", list(PAGES.keys()), label_visibility="collapsed")

        st.divider()
        st.caption("**Config summary**")
        areas = config.get("areas", [])
        st.caption(f"Areas: {', '.join(areas)}")
        st.caption(f"Lookback: {config.get('update_lookback_days', 35)} days")
        st.caption(f"Timezone: {config.get('display_timezone', 'UTC')}")

    PAGES[page]()


if __name__ == "__main__":
    main()
