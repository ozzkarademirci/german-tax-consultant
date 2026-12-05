"""Driven ports: what the core needs from the outside world.

Each port is small and role-based (interface segregation). Adapters implement them;
use cases depend only on these Protocols (dependency inversion).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from taxa.application.dto import (
    ArchiveResult,
    ReviewRow,
    ReviewSheetContents,
    StoredDocument,
    SummaryRow,
)
from taxa.domain.catalog import Catalog
from taxa.domain.categorization import Categorization
from taxa.domain.transaction import RawTransaction, Transaction


class Clock(Protocol):
    def now(self) -> datetime: ...


class DocumentStore(Protocol):
    """Content-addressed archive of imported originals."""

    def add(self, source: Path) -> ArchiveResult:
        """Archive `source`. Identical content is stored once (`is_new=False` afterwards)."""
        ...

    def find_existing(self, source: Path) -> StoredDocument | None:
        """The archived document with identical content, if any. Raises `DocumentNotFound`."""
        ...

    def get(self, document_id: str) -> StoredDocument | None: ...

    def list_all(self) -> list[StoredDocument]:
        """Newest first."""
        ...


class StatementParser(Protocol):
    """Turns one document into raw transactions. Raises domain errors only."""

    def supports(self, path: Path) -> bool: ...

    def parse(self, path: Path) -> list[RawTransaction]: ...


class TransactionRepository(Protocol):
    def add_many(self, transactions: Sequence[Transaction]) -> int:
        """Persist; ids that already exist are ignored. Returns the number newly stored."""
        ...

    def find(self, year: int | None = None) -> list[Transaction]:
        """Ordered by booking date; ties keep insertion order."""
        ...


class SummaryExporter(Protocol):
    def export(self, rows: Sequence[SummaryRow], destination: Path) -> None: ...


class LLM(Protocol):
    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Answer as a JSON object. Raises `InvalidLLMOutput` or `LLMUnavailable`."""
        ...


class CatalogProvider(Protocol):
    def load(self) -> Catalog: ...


class CategorizationRepository(Protocol):
    def get(self, transaction_id: str) -> Categorization | None: ...

    def find_all(self) -> list[Categorization]: ...

    def save_many(self, items: Sequence[Categorization]) -> None:
        """Upsert by transaction id."""
        ...


class ReviewSheet(Protocol):
    """The medium in which the user reviews categorizations (a CSV now, a UI later)."""

    def write(self, rows: Sequence[ReviewRow], destination: Path) -> None: ...

    def read(self, source: Path) -> ReviewSheetContents: ...
