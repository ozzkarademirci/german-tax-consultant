"""Shared read model: one review row per transaction with its current categorization."""

from __future__ import annotations

from taxa.application.dto import ReviewRow
from taxa.application.ports.driven import (
    CatalogProvider,
    CategorizationRepository,
    TransactionRepository,
)
from taxa.domain.errors import UnknownCategory

UNCATEGORIZED = "uncategorized"
UNKNOWN_CATEGORY_NAME = "(unbekannte Kategorie)"


def build_review_rows(
    *,
    transactions: TransactionRepository,
    categorizations: CategorizationRepository,
    catalog: CatalogProvider,
    year: int | None,
) -> list[ReviewRow]:
    loaded = catalog.load()
    by_transaction = {c.transaction_id: c for c in categorizations.find_all()}
    rows: list[ReviewRow] = []
    for tx in transactions.find(year):
        current = by_transaction.get(tx.id)
        category_name = ""
        if current is not None:
            try:
                category_name = loaded.get(current.category_id).name
            except UnknownCategory:
                category_name = UNKNOWN_CATEGORY_NAME
        rows.append(
            ReviewRow(
                transaction_id=tx.id,
                payee=tx.payee,
                booking_date=tx.booking_date,
                amount=tx.amount,
                reason=tx.reason,
                category_id=current.category_id if current else None,
                category_name=category_name,
                llm_reason=current.reason if current else "",
                confidence=current.confidence if current else None,
                status=current.status.value if current else UNCATEGORIZED,
            )
        )
    return rows
