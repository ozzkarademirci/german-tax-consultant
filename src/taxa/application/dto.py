"""Request/response data for use cases. The only types driving adapters need to know."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from taxa.domain.catalog import Category


@dataclass(frozen=True, slots=True)
class StoredDocument:
    id: str  # sha256 hex digest of the content
    name: str  # original file name
    path: Path  # location of the archived copy
    size: int
    imported_at: datetime


@dataclass(frozen=True, slots=True)
class ArchiveResult:
    document: StoredDocument
    is_new: bool


@dataclass(frozen=True, slots=True)
class ImportRequest:
    paths: Sequence[Path]


@dataclass(frozen=True, slots=True)
class FileOutcome:
    path: Path
    document_id: str | None = None
    is_new_document: bool = False
    new_transactions: int = 0
    duplicate_transactions: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass(frozen=True, slots=True)
class ImportResult:
    outcomes: Sequence[FileOutcome]

    @property
    def new_transactions(self) -> int:
        return sum(o.new_transactions for o in self.outcomes)

    @property
    def duplicate_transactions(self) -> int:
        return sum(o.duplicate_transactions for o in self.outcomes)

    @property
    def failed(self) -> int:
        return sum(1 for o in self.outcomes if not o.ok)


@dataclass(frozen=True, slots=True)
class ListDocumentsResult:
    documents: Sequence[StoredDocument]


@dataclass(frozen=True, slots=True)
class SummaryRequest:
    year: int | None = None


@dataclass(frozen=True, slots=True)
class SummaryRow:
    transaction_id: str
    payee: str
    booking_date: date
    amount: Decimal
    currency: str
    reason: str
    source: str


@dataclass(frozen=True, slots=True)
class SummaryResult:
    rows: Sequence[SummaryRow]


@dataclass(frozen=True, slots=True)
class ExportSummaryRequest:
    destination: Path
    year: int | None = None


@dataclass(frozen=True, slots=True)
class ExportSummaryResult:
    rows_written: int
    destination: Path


@dataclass(frozen=True, slots=True)
class CategorizeRequest:
    year: int | None = None
    recategorize: bool = False
    batch_size: int = 10
    on_progress: Callable[[int, int], None] | None = None


@dataclass(frozen=True, slots=True)
class CategorizeResult:
    categorized: int  # classified in this run, including needs_review
    needs_review: int
    skipped: int  # locked or already proposed


@dataclass(frozen=True, slots=True)
class RowEdit:
    """A user decision about one transaction. `category_id=None, confirm=True` = accept as is."""

    transaction_id: str
    category_id: int | None = None
    confirm: bool = False


@dataclass(frozen=True, slots=True)
class ReviewRequest:
    edits: Sequence[RowEdit]


@dataclass(frozen=True, slots=True)
class ReviewResult:
    updated: int
    unchanged: int
    errors: Sequence[str]


@dataclass(frozen=True, slots=True)
class ReviewRow:
    transaction_id: str
    payee: str
    booking_date: date
    amount: Decimal
    reason: str
    category_id: int | None
    category_name: str
    llm_reason: str
    confidence: float | None
    status: str  # a Status value, or "uncategorized"


@dataclass(frozen=True, slots=True)
class ListReviewRowsRequest:
    year: int | None = None


@dataclass(frozen=True, slots=True)
class ListReviewRowsResult:
    rows: Sequence[ReviewRow]


@dataclass(frozen=True, slots=True)
class ExportReviewRequest:
    destination: Path
    year: int | None = None


@dataclass(frozen=True, slots=True)
class ExportReviewResult:
    rows_written: int
    destination: Path


@dataclass(frozen=True, slots=True)
class ReviewSheetContents:
    edits: Sequence[RowEdit]
    errors: Sequence[str]


@dataclass(frozen=True, slots=True)
class ImportReviewRequest:
    source: Path


@dataclass(frozen=True, slots=True)
class ImportReviewResult:
    updated: int
    unchanged: int
    errors: Sequence[str]


@dataclass(frozen=True, slots=True)
class ListCatalogResult:
    categories: Sequence[Category]
