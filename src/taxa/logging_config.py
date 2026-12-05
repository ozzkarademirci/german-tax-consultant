"""The one place that configures logging (AC-00.10); called from the entry point only."""

from __future__ import annotations

import logging
from typing import TextIO

LOGGER_NAME = "taxa"
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"
_LEVELS = {"DEBUG": logging.DEBUG, "INFO": logging.INFO, "WARNING": logging.WARNING}
_LEVELS["ERROR"] = logging.ERROR


def resolve_level(name: str, default: int) -> int:
    """Map a level name to a logging level; unknown or empty names give `default`."""
    return _LEVELS.get(name.strip().upper(), default)


def configure_logging(level: int, stream: TextIO | None = None) -> None:
    """Send `taxa.*` logs to `stream` (default stderr). Calling it again replaces the handler."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        if getattr(handler, "_taxa_handler", False):
            logger.removeHandler(handler)
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter(FORMAT, DATE_FORMAT))
    handler._taxa_handler = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    logger.setLevel(level)
