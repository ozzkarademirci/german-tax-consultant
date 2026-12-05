from __future__ import annotations

import stat
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from taxa.adapters.driven.storage.json_repositories import JsonTransactionRepository
from taxa.application.ports.driven import TransactionRepository
from taxa.domain.errors import StorageCorrupt
from taxa.domain.transaction import Transaction
from tests.contract.transaction_repository_contract import TransactionRepositoryContract, tx


class TestJsonTransactionRepositoryContract(TransactionRepositoryContract):
    def make_repo(self, tmp_path: Path) -> TransactionRepository:
        return JsonTransactionRepository(root=tmp_path / "data")


def test_ac01_20_persists_across_instances_with_exact_decimals(tmp_path: Path) -> None:
    root = tmp_path / "data"
    original = Transaction.create(
        booking_date=date(2025, 2, 3),
        amount=Decimal("-0.10"),
        payee="Bäckerei Ünal",
        reason="Brötchen\nund mehr",
        occurrence_index=1,
        currency="EUR",
        source_doc_id="abc",
    )
    JsonTransactionRepository(root=root).add_many([original])

    (loaded,) = JsonTransactionRepository(root=root).find()

    assert loaded == original
    assert loaded.amount == Decimal("-0.10")
    assert isinstance(loaded.amount, Decimal)


def test_ac01_21_file_is_private_and_atomic(tmp_path: Path) -> None:
    root = tmp_path / "data"
    repo = JsonTransactionRepository(root=root)
    repo.add_many([tx("A", date(2025, 1, 1))])

    target = root / "transactions.json"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert [p.name for p in root.iterdir()] == ["transactions.json"]  # no temp leftovers


def test_ac01_22_corrupt_file_raises(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "transactions.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(StorageCorrupt):
        JsonTransactionRepository(root=root).find()


def test_ac01_22_wrong_shape_raises(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "transactions.json").write_text('[{"id": "x"}]', encoding="utf-8")

    with pytest.raises(StorageCorrupt):
        JsonTransactionRepository(root=root).find()


def test_ac01_20_missing_file_means_empty(tmp_path: Path) -> None:
    assert JsonTransactionRepository(root=tmp_path / "data").find() == []
