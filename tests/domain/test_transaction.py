import dataclasses
from datetime import date
from decimal import Decimal

import pytest

from taxa.domain.transaction import Transaction, transaction_id

BASE = {
    "booking_date": date(2025, 3, 4),
    "amount": Decimal("-12.30"),
    "payee": "Muster Apotheke",
    "reason": "Rezept 123",
    "occurrence_index": 0,
}


def test_ac00_8_id_is_deterministic() -> None:
    assert transaction_id(**BASE) == transaction_id(**BASE)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "change",
    [
        {"booking_date": date(2025, 3, 5)},
        {"amount": Decimal("-12.31")},
        {"payee": "Andere Apotheke"},
        {"reason": "Rezept 124"},
        {"occurrence_index": 1},
    ],
)
def test_ac00_8_id_changes_when_any_field_changes(change: dict[str, object]) -> None:
    assert transaction_id(**BASE) != transaction_id(**{**BASE, **change})  # type: ignore[arg-type]


def test_ac00_8_id_ignores_whitespace_noise() -> None:
    noisy = {**BASE, "payee": "  Muster   Apotheke ", "reason": "Rezept\n123"}
    assert transaction_id(**BASE) == transaction_id(**noisy)  # type: ignore[arg-type]


def test_ac00_8_equal_decimal_scales_give_same_id() -> None:
    other = {**BASE, "amount": Decimal("-12.3")}
    assert transaction_id(**BASE) == transaction_id(**other)  # type: ignore[arg-type]


def test_ac00_9_transaction_is_immutable() -> None:
    tx = Transaction.create(currency="EUR", source_doc_id="doc1", **BASE)  # type: ignore[arg-type]
    with pytest.raises(dataclasses.FrozenInstanceError):
        tx.payee = "x"  # type: ignore[misc]


def test_ac00_9_rejects_float_amount() -> None:
    with pytest.raises(TypeError):
        Transaction.create(
            currency="EUR",
            source_doc_id="doc1",
            **{**BASE, "amount": -12.3},  # type: ignore[arg-type]
        )


def test_ac00_8_create_sets_id_from_fields() -> None:
    tx = Transaction.create(currency="EUR", source_doc_id="doc1", **BASE)  # type: ignore[arg-type]
    assert tx.id == transaction_id(**BASE)  # type: ignore[arg-type]
    assert tx.currency == "EUR"
    assert tx.source_doc_id == "doc1"
