"""Runtime settings. Time and home-directory lookups live here, never in the core."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DIR_NAME = ".german-tax-consultant"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_TEXT_MODEL = "qwen2.5:7b"
_TRUTHY = {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    ollama_url: str = DEFAULT_OLLAMA_URL
    text_model: str = DEFAULT_TEXT_MODEL
    allow_remote_llm: bool = False
    log_level: str = ""


def load_settings(env: Mapping[str, str] | None = None, home: Path | None = None) -> Settings:
    environment = os.environ if env is None else env
    configured = environment.get("TAXA_DATA_DIR", "").strip()
    data_dir = (
        Path(configured).expanduser() if configured else (home or Path.home()) / DEFAULT_DIR_NAME
    )
    return Settings(
        data_dir=data_dir,
        ollama_url=environment.get("TAXA_OLLAMA_URL", "").strip() or DEFAULT_OLLAMA_URL,
        text_model=environment.get("TAXA_TEXT_MODEL", "").strip() or DEFAULT_TEXT_MODEL,
        allow_remote_llm=environment.get("TAXA_ALLOW_REMOTE_LLM", "").strip().lower() in _TRUTHY,
        log_level=environment.get("TAXA_LOG_LEVEL", "").strip(),
    )
