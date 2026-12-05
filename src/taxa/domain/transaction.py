"""The Transaction entity and its deterministic identity."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


def _squash(text: str) -> str:
    return " ".join(text.split())


def transaction_id(
    *,
    booking_date: date,
    amount: Decimal,
    payee: str,
    reason: str,
    occurrence_index: int,
) -> str:
    """Stable id so re-imports and re-categorization are idempotent.

    `occurrence_index` tells apart identical lines inside one document.
    """
    parts = (
        booking_date.isoformat(),
        format(amount.normalize(), "f"),
        _squash(payee),
        _squash(reason),
        str(occurrence_index),
    )
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class RawTransaction:
    """What a parser extracts from a document, before identity and provenance are attached."""

    booking_date: date
    amount: Decimal
    payee: str
    reason: str
    currency: str = "EUR"


@dataclass(frozen=True, slots=True)
class Transaction:
    """One payment line. `amount < 0` means money out."""

    id: str
    booking_date: date
    amount: Decimal
    currency: str
    payee: str
    reason: str
    source_doc_id: str

    @classmethod
    def create(
        cls,
        *,
        booking_date: date,
        amount: Decimal,
        payee: str,
        reason: str,
        occurrence_index: int,
        currency: str,
        source_doc_id: str,
    ) -> Transaction:
        if not isinstance(amount, Decimal):
            raise TypeError(f"amount must be Decimal, got {type(amount).__name__}")
        payee = _squash(payee)
        reason = _squash(reason)
        return cls(
            id=transaction_id(
                booking_date=booking_date,
                amount=amount,
                payee=payee,
                reason=reason,
                occurrence_index=occurrence_index,
            ),
            booking_date=booking_date,
            amount=amount,
            currency=currency,
            payee=payee,
            reason=reason,
            source_doc_id=source_doc_id,
        )


def transactions_from_raw(
    raws: Iterable[RawTransaction], *, source_doc_id: str
) -> list[Transaction]:
    """Attach identity and provenance; identical lines are told apart by occurrence index."""
    seen: Counter[tuple[date, str, str, str]] = Counter()
    result: list[Transaction] = []
    for item in raws:
        key = (
            item.booking_date,
            format(item.amount.normalize(), "f"),
            _squash(item.payee),
            _squash(item.reason),
        )
        result.append(
            Transaction.create(
                booking_date=item.booking_date,
                amount=item.amount,
                payee=item.payee,
                reason=item.reason,
                occurrence_index=seen[key],
                currency=item.currency,
                source_doc_id=source_doc_id,
            )
        )
        seen[key] += 1
    return result
