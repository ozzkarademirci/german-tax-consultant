from __future__ import annotations

import io
import logging
from collections.abc import Iterator

import pytest

from taxa.config import load_settings
from taxa.logging_config import LOGGER_NAME, configure_logging, resolve_level


@pytest.fixture(autouse=True)
def clean_logger() -> Iterator[None]:
    logger = logging.getLogger(LOGGER_NAME)
    saved = (list(logger.handlers), logger.level)
    logger.handlers.clear()
    yield
    logger.handlers[:] = saved[0]
    logger.setLevel(saved[1])


def test_ac00_12_level_names_are_case_insensitive() -> None:
    assert resolve_level("debug", logging.WARNING) == logging.DEBUG
    assert resolve_level(" Info ", logging.WARNING) == logging.INFO
    assert resolve_level("WARNING", logging.INFO) == logging.WARNING
    assert resolve_level("error", logging.INFO) == logging.ERROR


def test_ac00_12_unknown_or_empty_level_falls_back_to_the_default() -> None:
    assert resolve_level("", logging.WARNING) == logging.WARNING
    assert resolve_level("loud", logging.INFO) == logging.INFO
    assert resolve_level("10", logging.INFO) == logging.INFO


def test_ac00_12_settings_read_the_level_from_the_environment() -> None:
    assert load_settings(env={"TAXA_LOG_LEVEL": " debug "}).log_level == "debug"
    assert load_settings(env={}).log_level == ""


def test_ac00_12_output_format_and_level_filter() -> None:
    stream = io.StringIO()
    configure_logging(logging.INFO, stream)

    child = logging.getLogger("taxa.some.module")
    child.debug("hidden")
    child.info("hello %s", "world")

    (line,) = stream.getvalue().splitlines()
    time_part, level, rest = line.split(" ", 2)
    assert len(time_part) == 19 and time_part[10] == "T"
    assert level == "INFO"
    assert rest.strip() == "taxa.some.module: hello world"


def test_ac00_12_configuring_twice_does_not_duplicate_output() -> None:
    first, second = io.StringIO(), io.StringIO()
    configure_logging(logging.INFO, first)
    configure_logging(logging.DEBUG, second)

    logging.getLogger("taxa.x").debug("once")

    assert first.getvalue() == ""
    assert second.getvalue().count("once") == 1
    assert len(logging.getLogger(LOGGER_NAME).handlers) == 1
