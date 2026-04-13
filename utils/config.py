"""Configuration and dataset registry loading."""

import os
from pathlib import Path

import yaml

# Project root: directory containing this file's parent package
PROJECT_ROOT = Path(__file__).resolve().parent.parent

_config_cache: dict | None = None
_datasets_cache: dict | None = None


def _load_dotenv() -> None:
    """Load .env file from project root if it exists (KEY=VALUE format)."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    with open(env_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("\"'")
            if key and key not in os.environ:
                os.environ[key] = value


def load_config(config_path: Path | None = None) -> dict:
    """Load config.yaml, merging with .env and environment variable overrides."""
    global _config_cache
    if _config_cache is not None and config_path is None:
        return _config_cache

    # Load .env before reading env vars
    _load_dotenv()

    if config_path is None:
        config_path = PROJECT_ROOT / "config.yaml"

    with open(config_path, "r") as f:
        config = yaml.safe_load(f)

    # Environment variable override for API key
    env_key = os.environ.get("ENTSOE_API_KEY")
    if env_key:
        config["entsoe_api_key"] = env_key

    # Resolve directory paths relative to project root
    dirs = config.get("directories", {})
    for key, rel_path in dirs.items():
        dirs[key] = str(PROJECT_ROOT / rel_path)

    # Resolve export_dir
    if config.get("export_dir"):
        config["export_dir"] = str(Path(config["export_dir"]).expanduser())
    else:
        config["export_dir"] = dirs.get("export", str(PROJECT_ROOT / "data" / "csv_export"))

    if config_path is None or config_path == PROJECT_ROOT / "config.yaml":
        _config_cache = config
    return config


def load_datasets(datasets_path: Path | None = None) -> dict:
    """Load the dataset registry from datasets.yaml."""
    global _datasets_cache
    if _datasets_cache is not None and datasets_path is None:
        return _datasets_cache

    if datasets_path is None:
        datasets_path = PROJECT_ROOT / "datasets.yaml"

    with open(datasets_path, "r") as f:
        datasets = yaml.safe_load(f)

    if datasets_path is None or datasets_path == PROJECT_ROOT / "datasets.yaml":
        _datasets_cache = datasets
    return datasets


def get_entsoe_api_key(config: dict) -> str:
    """Get the ENTSO-E API key, raising an error if not configured."""
    key = config.get("entsoe_api_key", "")
    if not key:
        raise ValueError(
            "ENTSO-E API key not configured. Set the ENTSOE_API_KEY environment "
            "variable or add it to config.yaml."
        )
    return key


# ENTSO-E bidding zone domain codes (EIC codes)
AREA_DOMAIN_MAP: dict[str, str] = {
    "DK1": "10YDK-1--------W",
    "DK2": "10YDK-2--------M",
    "DE-LU": "10Y1001A1001A82H",
    "SE3": "10Y1001A1001A44P",
    "SE4": "10Y1001A1001A45N",
    "NO2": "10Y1001A1001A38Y",
    "NL": "10YNL----------L",
    "PL": "10YPL-AREA-----S",
    "FR": "10YFR-RTE------C",
    "BE": "10YBE----------2",
}


def get_domain(area: str) -> str:
    """Map a human-readable area code to its ENTSO-E EIC domain code."""
    domain = AREA_DOMAIN_MAP.get(area)
    if domain is None:
        raise ValueError(
            f"Unknown area '{area}'. Known areas: {', '.join(AREA_DOMAIN_MAP.keys())}"
        )
    return domain
