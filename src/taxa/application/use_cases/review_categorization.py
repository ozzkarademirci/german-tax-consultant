"""Apply the user's decisions (edit / confirm) to categorizations."""

from __future__ import annotations

import logging
from dataclasses import replace

from taxa.application.dto import ReviewRequest, ReviewResult, RowEdit
from taxa.application.ports.driven import (
    CatalogProvider,
    CategorizationRepository,
    TransactionRepository,
)
from taxa.domain.categorization import Categorization, Source, Status

logger = logging.getLogger(__name__)

MANUAL_REASON = "Manuell zugewiesen"
EDITED_REASON = "Manuell geändert"


class ReviewCategorization:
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

    def execute(self, request: ReviewRequest) -> ReviewResult:
        known = {tx.id for tx in self._transactions.find()}
        assignable = {category.id for category in self._catalog.load().assignable()}
        changed: dict[str, Categorization] = {}
        unchanged = 0
        errors: list[str] = []

        for edit in request.edits:
            label = edit.transaction_id[:12]
            if edit.transaction_id not in known:
                errors.append(f"unknown transaction {label}")
                continue
            if edit.category_id is not None and edit.category_id not in assignable:
                errors.append(
                    f"category {edit.category_id} cannot be assigned (transaction {label})"
                )
                continue
            current = changed.get(edit.transaction_id) or self._categorizations.get(
                edit.transaction_id
            )
            outcome = self._apply(edit, current)
            if isinstance(outcome, str):
                errors.append(f"{outcome} (transaction {label})")
            elif outcome is None:
                unchanged += 1
            else:
                changed[edit.transaction_id] = outcome

        self._categorizations.save_many(list(changed.values()))
        logger.info(
            "review applied: %d updated, %d unchanged, %d error(s)",
            len(changed),
            unchanged,
            len(errors),
        )
        return ReviewResult(updated=len(changed), unchanged=unchanged, errors=errors)

    @staticmethod
    def _apply(edit: RowEdit, current: Categorization | None) -> Categorization | str | None:
        """Returns the new categorization, None if nothing changes, or an error message."""
        if edit.category_id is not None and (
            current is None or edit.category_id != current.category_id
        ):
            if current is None:
                return Categorization(
                    transaction_id=edit.transaction_id,
                    category_id=edit.category_id,
                    reason=MANUAL_REASON,
                    confidence=1.0,
                    status=Status.EDITED,
                    source=Source.USER,
                )
            return replace(current.edit(edit.category_id), reason=EDITED_REASON)

        wants_confirm = edit.confirm or edit.category_id is not None  # same category = confirm
        if not wants_confirm:
            return None
        if current is None:
            return "nothing to confirm: transaction is not categorized yet"
        if current.is_locked:
            return None
        return current.confirm()
