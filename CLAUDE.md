# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Python CLI tool for downloading, storing, aligning, and visualising European power market data from ENTSO-E Transparency Platform and Energidataservice.dk. Designed to run as a monthly job, appending new data without duplicates. CSV output is shared via OneDrive/SharePoint for colleagues using Excel.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run CLI (all subcommands)
python cli.py fetch --start 2020-01-01       # Initial historical fetch
python cli.py update                          # Incremental update (35-day lookback)
python cli.py align                           # Resample + compute derived series
python cli.py export --output-dir /path/      # Export year-split CSVs
python cli.py list-datasets                   # Show all registered datasets
python cli.py plot --price-timeseries DK1 DK2 --show

# API key required for ENTSO-E
export ENTSOE_API_KEY="your-key"
```

## Architecture

- **Single entry point**: `cli.py` — click-based CLI with subcommands: `fetch`, `update`, `align`, `export`, `plot`, `list-datasets`
- **Source adapters**: `sources/entsoe.py`, `sources/energidataservice.py` — each implements `fetch()` returning a DataFrame
- **Dataset registry**: `datasets.yaml` — YAML-driven, adding a new ENTSO-E dataset requires only a new YAML block
- **Config**: `config.yaml` — areas, API key, directories, lookback window, display timezone

## Key Design Decisions

- **All datetimes are UTC internally**. CET/CEST only in CSV exports and plot axes.
- **Parquet for local storage**, one file per `(source, dataset_key, area)`. Filename pattern: `{source}__{dataset_key}__{area}.parquet`.
- **CSV exports split by year** for Excel compatibility. Atomic writes via temp file + rename for OneDrive safety.
- **No ENTSO-E wrapper libraries** — raw REST API calls with XML parsing via lxml. Handles chunking (1-year max window), rate limiting (150ms between requests), exponential backoff on 429/5xx.
- **Energidataservice** uses JSON API with offset/limit pagination (5000 per page).
- **Cross-platform**: pathlib everywhere, no OS-specific assumptions.

## Data Flow

```
API Sources → data/raw/ (Parquet) → data/aligned/{hourly,quarterly}/ → data/derived/ → CSV export / plots/
```

## Module Map

- `utils/config.py` — config & dataset registry loading, ENTSO-E EIC domain codes
- `utils/io.py` — Parquet read/write/upsert, atomic CSV writes, filename parsing
- `utils/time.py` — timezone helpers, date range chunking
- `utils/logging.py` — console + rotating file log setup
- `processing/align.py` — resample raw to hourly (mean/VWAP) and quarterly (ffill)
- `processing/derive.py` — flow summaries, price averages, generation mix percentages
- `processing/export.py` — year-split CSV export, INDEX.csv, README.txt generation
- `plotting/charts.py` — 6 chart types with custom matplotlib style
