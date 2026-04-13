"""Directory and storage path helpers."""

from pathlib import Path


def get_raw_dir(config: dict) -> Path:
    """Return the raw data directory."""
    return Path(config["directories"]["raw"])


def get_aligned_dir(config: dict) -> Path:
    """Return the aligned data directory."""
    return Path(config["directories"]["aligned"])


def get_derived_dir(config: dict) -> Path:
    """Return the derived data directory."""
    return Path(config["directories"]["derived"])


def get_export_dir(config: dict) -> Path:
    """Return the export directory."""
    return Path(config["export_dir"])


def get_plots_dir(config: dict) -> Path:
    """Return the plots directory."""
    return Path(config["directories"]["plots"])


def get_cache_dirs(config: dict) -> dict[str, Path]:
    """Return directories treated as cache-like outputs."""
    return {
        "aligned": get_aligned_dir(config),
        "derived": get_derived_dir(config),
        "plots": get_plots_dir(config),
    }


def get_all_data_dirs(config: dict) -> dict[str, Path]:
    """Return all main storage directories."""
    return {
        "raw": get_raw_dir(config),
        "aligned": get_aligned_dir(config),
        "derived": get_derived_dir(config),
        "export": get_export_dir(config),
        "plots": get_plots_dir(config),
    }