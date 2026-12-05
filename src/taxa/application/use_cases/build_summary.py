"""Build the normalized payment list (payee, date, amount, reason)."""

from __future__ import annotations

from taxa.application.dto import SummaryRequest, SummaryResult, SummaryRow
from taxa.application.ports.driven import DocumentStore, TransactionRepository


class BuildSummary:
    def __init__(self, *, transactions: TransactionRepository, documents: DocumentStore) -> None:
        self._transactions = transactions
        self._documents = documents

    def execute(self, request: SummaryRequest) -> SummaryResult:
        rows = []
        for tx in self._transactions.find(request.year):
            document = self._documents.get(tx.source_doc_id)
            rows.append(
                SummaryRow(
                    transaction_id=tx.id,
                    payee=tx.payee,
                    booking_date=tx.booking_date,
                    amount=tx.amount,
                    currency=tx.currency,
                    reason=tx.reason,
                    source=document.name if document else "",
                )
            )
        return SummaryResult(rows=rows)
