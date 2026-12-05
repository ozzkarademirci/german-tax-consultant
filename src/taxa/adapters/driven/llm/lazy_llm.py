"""Defers building the real LLM client until it is first used.

Commands that never call the LLM (import, summarize, ...) then work even if the LLM
settings are invalid or the endpoint is refused.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from taxa.application.ports.driven import LLM


class LazyLLM:
    def __init__(self, factory: Callable[[], LLM]) -> None:
        self._factory = factory
        self._instance: LLM | None = None

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        if self._instance is None:
            self._instance = self._factory()
        return self._instance.generate_json(system=system, prompt=prompt, schema=schema)
