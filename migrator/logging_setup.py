"""Logging configuration."""

from __future__ import annotations

import logging
from pathlib import Path


def setup_logging(directory: Path, filename: Path) -> None:
    """Configure the root logger."""
    directory.mkdir(exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s: %(message)s",
        datefmt="%d-%m-%Y %H:%M:%S",
        handlers=[
            logging.FileHandler(filename),
            logging.StreamHandler(),
        ],
    )
