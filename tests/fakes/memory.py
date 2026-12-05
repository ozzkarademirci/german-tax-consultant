"""In-memory implementations of the driven ports, used by use-case tests."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from taxa.application.dto import (
    ArchiveResult,
    ReviewRow,
    ReviewSheetContents,
    StoredDocument,
    SummaryRow,
)
from taxa.domain.catalog import Catalog
from taxa.domain.categorization import Categorization
from taxa.domain.errors import DocumentNotFound
from taxa.domain.transaction import RawTransaction, Transaction


class TickingClock:
    """Deterministic clock; every call advances by one second."""

    def __init__(self, start: datetime | None = None) -> None:
        self._current = start or datetime(2026, 1, 1, 12, 0, 0)

    def now(self) -> datetime:
        value = self._current
        self._current += timedelta(seconds=1)
        return value


class InMemoryDocumentStore:
    def __init__(self, clock: TickingClock | None = None) -> None:
        self._clock = clock or TickingClock()
        self._docs: dict[str, StoredDocument] = {}
        self.contents: dict[str, bytes] = {}

    def add(self, source: Path) -> ArchiveResult:
        try:
            data = source.read_bytes()
        except FileNotFoundError:
            raise DocumentNotFound(f"file not found: {source.name}") from None
        doc_id = hashlib.sha256(data).hexdigest()
        existing = self._docs.get(doc_id)
        if existing is not None:
            return ArchiveResult(document=existing, is_new=False)
        doc = StoredDocument(
            id=doc_id,
            name=source.name,
            path=Path("/memory") / f"{doc_id[:12]}-{source.name}",
            size=len(data),
            imported_at=self._clock.now(),
        )
        self._docs[doc_id] = doc
        self.contents[doc_id] = data
        return ArchiveResult(document=doc, is_new=True)

    def find_existing(self, source: Path) -> StoredDocument | None:
        try:
            data = source.read_bytes()
        except FileNotFoundError:
            raise DocumentNotFound(f"file not found: {source.name}") from None
        return self._docs.get(hashlib.sha256(data).hexdigest())

    def get(self, document_id: str) -> StoredDocument | None:
        return self._docs.get(document_id)

    def list_all(self) -> list[StoredDocument]:
        return sorted(self._docs.values(), key=lambda d: d.imported_at, reverse=True)


class InMemoryTransactionRepository:
    def __init__(self) -> None:
        self._by_id: dict[str, Transaction] = {}

    def add_many(self, transactions: Sequence[Transaction]) -> int:
        added = 0
        for tx in transactions:
            if tx.id not in self._by_id:
                self._by_id[tx.id] = tx
                added += 1
        return added

    def find(self, year: int | None = None) -> list[Transaction]:
        items = [t for t in self._by_id.values() if year is None or t.booking_date.year == year]
        return sorted(items, key=lambda t: t.booking_date)  # stable: keeps insertion order


class FakeParser:
    """Configurable parser: matches by suffix, returns canned rows or raises."""

    def __init__(
        self,
        suffix: str,
        rows: list[RawTransaction] | Callable[[Path], list[RawTransaction]] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._suffix = suffix
        self._rows = rows if rows is not None else []
        self._error = error
        self.parse_calls: list[Path] = []

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() == self._suffix

    def parse(self, path: Path) -> list[RawTransaction]:
        self.parse_calls.append(path)
        if self._error is not None:
            raise self._error
        return self._rows(path) if callable(self._rows) else list(self._rows)


class RecordingSummaryExporter:
    def __init__(self) -> None:
        self.exports: list[tuple[list[SummaryRow], Path]] = []

    def export(self, rows: Sequence[SummaryRow], destination: Path) -> None:
        self.exports.append((list(rows), destination))


class InMemoryCategorizationRepository:
    def __init__(self) -> None:
        self._by_tx: dict[str, Categorization] = {}

    def get(self, transaction_id: str) -> Categorization | None:
        return self._by_tx.get(transaction_id)

    def find_all(self) -> list[Categorization]:
        return list(self._by_tx.values())

    def save_many(self, items: Sequence[Categorization]) -> None:
        for item in items:
            self._by_tx[item.transaction_id] = item


class StaticCatalogProvider:
    def __init__(self, catalog: Catalog) -> None:
        self._catalog = catalog

    def load(self) -> Catalog:
        return self._catalog


class FakeLLM:
    """Scripted LLM. Each entry is a dict answer, an Exception to raise, or a callable
    receiving the call index and prompt. Records every call for assertions."""

    def __init__(self, *answers: Any) -> None:
        self._answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        index = len(self.calls)
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        if index >= len(self._answers):
            raise AssertionError(f"unexpected LLM call #{index + 1}")
        answer = self._answers[index]
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer(index, prompt)  # type: ignore[no-any-return]
        return answer  # type: ignore[no-any-return]


class InMemoryReviewSheet:
    def __init__(self, contents: ReviewSheetContents | None = None) -> None:
        self.written: list[tuple[list[ReviewRow], Path]] = []
        self._contents = contents or ReviewSheetContents(edits=[], errors=[])

    def write(self, rows: Sequence[ReviewRow], destination: Path) -> None:
        self.written.append((list(rows), destination))

    def read(self, source: Path) -> ReviewSheetContents:
        return self._contents
