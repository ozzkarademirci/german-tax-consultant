"""Loads the tax-return catalog from YAML (shipped default or a user file)."""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from taxa.domain.catalog import Catalog, Category, Direction
from taxa.domain.errors import InvalidCatalog


class YamlCatalogProvider:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path

    def load(self) -> Catalog:
        document = self._read()
        entries = document.get("categories") if isinstance(document, dict) else None
        if not isinstance(entries, list):
            raise InvalidCatalog("catalog must be a mapping with a 'categories' list")
        return Catalog(
            self._to_category(entry, position) for position, entry in enumerate(entries, 1)
        )

    def _read(self) -> Any:
        try:
            if self._path is None:
                text = (
                    resources.files("taxa.adapters.driven.catalog")
                    .joinpath("catalog.yaml")
                    .read_text(encoding="utf-8")
                )
            else:
                text = self._path.read_text(encoding="utf-8")
            return yaml.safe_load(text)
        except (OSError, UnicodeDecodeError):
            raise InvalidCatalog("catalog file is missing or unreadable") from None
        except yaml.YAMLError:
            raise InvalidCatalog("catalog file is not valid YAML") from None

    @staticmethod
    def _to_category(entry: Any, position: int) -> Category:
        where = f"catalog entry #{position}"
        if not isinstance(entry, dict):
            raise InvalidCatalog(f"{where} must be a mapping")
        category_id = entry.get("id")
        name = entry.get("name")
        if isinstance(category_id, bool) or not isinstance(category_id, int):
            raise InvalidCatalog(f"{where}: 'id' must be an integer")
        if not isinstance(name, str) or not name.strip():
            raise InvalidCatalog(f"{where}: 'name' is required")
        relevant = entry.get("payment_relevant", False)
        if not isinstance(relevant, bool):
            raise InvalidCatalog(f"{where}: 'payment_relevant' must be true or false")
        try:
            direction = Direction(entry.get("direction", "either"))
        except ValueError:
            raise InvalidCatalog(
                f"{where}: 'direction' must be expense, income or either"
            ) from None
        return Category(
            id=category_id,
            name=name.strip(),
            section=str(entry.get("section", "") or ""),
            payment_relevant=relevant,
            direction=direction,
            hint=str(entry.get("hint", "") or ""),
        )
