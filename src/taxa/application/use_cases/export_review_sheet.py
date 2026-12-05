"""Write the categorized payment list for the user to review."""

from __future__ import annotations

from taxa.application.dto import ExportReviewRequest, ExportReviewResult
from taxa.application.ports.driven import (
    CatalogProvider,
    CategorizationRepository,
    ReviewSheet,
    TransactionRepository,
)
from taxa.application.review_rows import build_review_rows


class ExportReviewSheet:
    def __init__(
        self,
        *,
        transactions: TransactionRepository,
        categorizations: CategorizationRepository,
        catalog: CatalogProvider,
        sheet: ReviewSheet,
    ) -> None:
        self._transactions = transactions
        self._categorizations = categorizations
        self._catalog = catalog
        self._sheet = sheet

    def execute(self, request: ExportReviewRequest) -> ExportReviewResult:
        rows = build_review_rows(
            transactions=self._transactions,
            categorizations=self._categorizations,
            catalog=self._catalog,
            year=request.year,
        )
        self._sheet.write(rows, request.destination)
        return ExportReviewResult(rows_written=len(rows), destination=request.destination)
