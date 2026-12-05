"""Propose a catalog category for each transaction with the local LLM."""

from __future__ import annotations

import logging

from taxa.application.categorizer import BatchClassifier, Classification
from taxa.application.dto import CategorizeRequest, CategorizeResult
from taxa.application.ports.driven import (
    LLM,
    CatalogProvider,
    CategorizationRepository,
    TransactionRepository,
)
from taxa.domain.catalog import NOT_TAX_RELEVANT_ID
from taxa.domain.categorization import Categorization, Source, Status
from taxa.domain.errors import TaxaError
from taxa.domain.transaction import Transaction

logger = logging.getLogger(__name__)

MIN_CONFIDENCE = 0.5
FAILED_REASON = "Automatische Einordnung fehlgeschlagen - bitte manuell prüfen"


class CategorizeTransactions:
    def __init__(
        self,
        *,
        transactions: TransactionRepository,
        categorizations: CategorizationRepository,
        catalog: CatalogProvider,
        llm: LLM,
    ) -> None:
        self._transactions = transactions
        self._categorizations = categorizations
        self._catalog = catalog
        self._llm = llm

    def execute(self, request: CategorizeRequest) -> CategorizeResult:
        if request.batch_size < 1:
            raise ValueError("batch_size must be at least 1")

        existing = {c.transaction_id: c for c in self._categorizations.find_all()}
        todo: list[Transaction] = []
        skipped = 0
        for tx in self._transactions.find(request.year):
            if self._needs_classification(existing.get(tx.id), request.recategorize):
                todo.append(tx)
            else:
                skipped += 1
        logger.info("categorize started: %d to classify, %d skipped", len(todo), skipped)
        if not todo:
            return CategorizeResult(categorized=0, needs_review=0, skipped=skipped)

        classifier = BatchClassifier(self._llm, self._catalog.load())
        needs_review = 0
        for start in range(0, len(todo), request.batch_size):
            batch = todo[start : start + request.batch_size]
            try:
                outcomes = classifier.classify(batch)
            except TaxaError as exc:
                logger.error(
                    "categorize aborted after %d of %d: %s", start, len(todo), type(exc).__name__
                )
                raise
            failed = sum(1 for outcome in outcomes if outcome is None)
            if failed:
                logger.warning("%d of %d in this batch could not be classified", failed, len(batch))
            results = [
                self._to_categorization(tx, outcome)
                for tx, outcome in zip(batch, outcomes, strict=True)
            ]
            self._categorizations.save_many(results)  # progress survives a later failure
            needs_review += sum(1 for c in results if c.status is Status.NEEDS_REVIEW)
            logger.debug("batch classified: %d/%d", start + len(batch), len(todo))
            if request.on_progress is not None:
                request.on_progress(start + len(batch), len(todo))
        logger.info(
            "categorize finished: %d categorized, %d need review, %d skipped",
            len(todo),
            needs_review,
            skipped,
        )
        return CategorizeResult(categorized=len(todo), needs_review=needs_review, skipped=skipped)

    @staticmethod
    def _needs_classification(current: Categorization | None, recategorize: bool) -> bool:
        if current is None or current.status is Status.NEEDS_REVIEW:
            return True
        return recategorize and not current.is_locked

    @staticmethod
    def _to_categorization(tx: Transaction, outcome: Classification | None) -> Categorization:
        if outcome is None:
            return Categorization(
                transaction_id=tx.id,
                category_id=NOT_TAX_RELEVANT_ID,
                reason=FAILED_REASON,
                confidence=0.0,
                status=Status.NEEDS_REVIEW,
                source=Source.LLM,
            )
        status = Status.PROPOSED if outcome.confidence >= MIN_CONFIDENCE else Status.NEEDS_REVIEW
        return Categorization(
            transaction_id=tx.id,
            category_id=outcome.category_id,
            reason=outcome.reason,
            confidence=outcome.confidence,
            status=status,
            source=Source.LLM,
        )
