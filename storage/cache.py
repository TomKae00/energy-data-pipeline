"""Cache cleanup helpers for aligned, derived, and plot outputs."""

import shutil
from pathlib import Path


def clear_directory_contents(path: Path, logger) -> None:
    """Delete all contents of a directory, but keep the directory itself."""
    if not path.exists():
        logger.info("Directory does not exist, skipping: %s", path)
        return

    for item in path.iterdir():
        try:
            if item.is_file() or item.is_symlink():
                item.unlink()
            elif item.is_dir():
                shutil.rmtree(item)
        except Exception as exc:
            logger.error("Failed to delete %s: %s", item, exc)


def clean_named_directories(targets: dict[str, Path], logger) -> None:
    """Clean multiple named directories."""
    for name, path in targets.items():
        logger.info("Cleaning %s: %s", name, path)
        clear_directory_contents(path, logger)


def existing_named_directories(targets: dict[str, Path]) -> dict[str, Path]:
    """Return only directories that currently exist."""
    return {name: path for name, path in targets.items() if path.exists()}


def format_cleanup_targets(targets: dict[str, Path]) -> list[str]:
    """Return printable descriptions of cleanup targets."""
    return [f"{name}: {path}" for name, path in targets.items()]