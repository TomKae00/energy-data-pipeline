"""Logging configuration — console + rotating file."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from utils.config import PROJECT_ROOT, load_config

_configured = False


def setup_logging(verbose: bool = False) -> logging.Logger:
    """Configure root logger with console and rotating file handlers."""
    global _configured
    if _configured:
        return logging.getLogger("energy_data")

    config = load_config()
    logger = logging.getLogger("energy_data")
    logger.setLevel(logging.DEBUG)

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console_fmt = logging.Formatter("%(levelname)-8s %(message)s")
    console.setFormatter(console_fmt)
    logger.addHandler(console)

    # File handler
    log_path = PROJECT_ROOT / config.get("log_file", "energy_data.log")
    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=config.get("log_max_bytes", 5_242_880),
        backupCount=config.get("log_backup_count", 3),
    )
    file_handler.setLevel(logging.DEBUG)
    file_fmt = logging.Formatter(
        "%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(file_fmt)
    logger.addHandler(file_handler)

    _configured = True
    return logger


def get_logger(name: str = "energy_data") -> logging.Logger:
    """Get a child logger."""
    return logging.getLogger(name)
