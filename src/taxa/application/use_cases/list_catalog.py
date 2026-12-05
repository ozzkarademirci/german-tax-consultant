"""List the categories a payment can be assigned to."""

from __future__ import annotations

from taxa.application.dto import ListCatalogResult
from taxa.application.ports.driven import CatalogProvider


class ListCatalog:
    def __init__(self, *, catalog: CatalogProvider) -> None:
        self._catalog = catalog

    def execute(self) -> ListCatalogResult:
        return ListCatalogResult(categories=self._catalog.load().assignable())
