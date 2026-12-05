"""Contract every TransactionRepository implementation must satisfy (Liskov)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal
from pathlib import Path

from taxa.application.ports.driven import TransactionRepository
from taxa.domain.transaction import Transaction


def tx(payee: str, booking_date: date, amount: str = "-1.00", index: int = 0) -> Transaction:
    return Transaction.create(
        booking_date=booking_date,
        amount=Decimal(amount),
        payee=payee,
        reason="r",
        occurrence_index=index,
        currency="EUR",
        source_doc_id="doc",
    )


class TransactionRepositoryContract(ABC):
    @abstractmethod
    def make_repo(self, tmp_path: Path) -> TransactionRepository: ...

    def test_ac01_13_add_many_counts_only_new_and_ignores_existing(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        a = tx("A", date(2025, 1, 1))
        b = tx("B", date(2025, 1, 2))

        assert repo.add_many([a, b]) == 2
        assert repo.add_many([a, tx("C", date(2025, 1, 3))]) == 1
        assert len(repo.find()) == 3

    def test_ac01_13_add_many_ignores_duplicates_inside_one_call(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        a = tx("A", date(2025, 1, 1))

        assert repo.add_many([a, a]) == 1

    def test_ac01_14_find_filters_by_year(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        repo.add_many([tx("old", date(2024, 12, 31)), tx("new", date(2025, 1, 1))])

        assert [t.payee for t in repo.find(2025)] == ["new"]
        assert [t.payee for t in repo.find(2024)] == ["old"]
        assert len(repo.find(None)) == 2

    def test_ac01_14_find_orders_by_date_then_insertion(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        repo.add_many(
            [
                tx("third", date(2025, 3, 1)),
                tx("first-a", date(2025, 1, 1)),
                tx("first-b", date(2025, 1, 1)),
            ]
        )

        assert [t.payee for t in repo.find()] == ["first-a", "first-b", "third"]

    def test_ac01_14_roundtrip_preserves_fields(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        original = tx("Müller & Söhne", date(2025, 6, 7), "-1234.50", index=2)
        repo.add_many([original])

        assert repo.find() == [original]
