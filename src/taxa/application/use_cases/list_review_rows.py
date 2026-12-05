"""Return the categorized payment list as data (for adapters that render it themselves)."""

from __future__ import annotations

from taxa.application.dto import ListReviewRowsRequest, ListReviewRowsResult
from taxa.application.ports.driven import (
    CatalogProvider,
    CategorizationRepository,
    TransactionRepository,
)
from taxa.application.review_rows import build_review_rows


class ListReviewRows:
    def __init__(
        self,
        *,
        transactions: TransactionRepository,
        categorizations: CategorizationRepository,
        catalog: CatalogProvider,
    ) -> None:
        self._transactions = transactions
        self._categorizations = categorizations
        self._catalog = catalog

    def execute(self, request: ListReviewRowsRequest) -> ListReviewRowsResult:
        return ListReviewRowsResult(
            rows=build_review_rows(
                transactions=self._transactions,
                categorizations=self._categorizations,
                catalog=self._catalog,
                year=request.year,
            )
        )
