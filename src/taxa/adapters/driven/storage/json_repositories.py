"""JSON-file persistence for transactions (swap for SQLite later behind the same port)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from taxa.adapters.driven.private_fs import write_private_atomic
from taxa.domain.categorization import Categorization, Source, Status
from taxa.domain.errors import StorageCorrupt
from taxa.domain.transaction import Transaction


class JsonTransactionRepository:
    def __init__(self, *, root: Path) -> None:
        self._path = root / "transactions.json"

    def add_many(self, transactions: Sequence[Transaction]) -> int:
        stored = {tx.id: tx for tx in self._load()}
        added = 0
        for tx in transactions:
            if tx.id not in stored:
                stored[tx.id] = tx
                added += 1
        if added:
            self._save(list(stored.values()))
        return added

    def find(self, year: int | None = None) -> list[Transaction]:
        items = [tx for tx in self._load() if year is None or tx.booking_date.year == year]
        return sorted(items, key=lambda tx: tx.booking_date)  # stable: insertion order on ties

    def _load(self) -> list[Transaction]:
        if not self._path.exists():
            return []
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            return [
                Transaction(
                    id=item["id"],
                    booking_date=date.fromisoformat(item["booking_date"]),
                    amount=Decimal(item["amount"]),
                    currency=item["currency"],
                    payee=item["payee"],
                    reason=item["reason"],
                    source_doc_id=item["source_doc_id"],
                )
                for item in payload
            ]
        except (OSError, ValueError, KeyError, TypeError, InvalidOperation) as exc:
            raise StorageCorrupt(f"unreadable transactions file: {self._path.name}") from exc

    def _save(self, transactions: list[Transaction]) -> None:
        payload = [
            {
                "id": tx.id,
                "booking_date": tx.booking_date.isoformat(),
                "amount": str(tx.amount),
                "currency": tx.currency,
                "payee": tx.payee,
                "reason": tx.reason,
                "source_doc_id": tx.source_doc_id,
            }
            for tx in transactions
        ]
        write_private_atomic(
            self._path, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        )


class JsonCategorizationRepository:
    def __init__(self, *, root: Path) -> None:
        self._path = root / "categorizations.json"

    def get(self, transaction_id: str) -> Categorization | None:
        return self._load().get(transaction_id)

    def find_all(self) -> list[Categorization]:
        return list(self._load().values())

    def save_many(self, items: Sequence[Categorization]) -> None:
        if not items:
            return
        stored = self._load()
        for item in items:
            stored[item.transaction_id] = item
        payload = [
            {
                "transaction_id": c.transaction_id,
                "category_id": c.category_id,
                "reason": c.reason,
                "confidence": c.confidence,
                "status": c.status.value,
                "source": c.source.value,
            }
            for c in stored.values()
        ]
        write_private_atomic(
            self._path, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        )

    def _load(self) -> dict[str, Categorization]:
        if not self._path.exists():
            return {}
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            items = [
                Categorization(
                    transaction_id=str(entry["transaction_id"]),
                    category_id=int(entry["category_id"]),
                    reason=str(entry["reason"]),
                    confidence=float(entry["confidence"]),
                    status=Status(entry["status"]),
                    source=Source(entry["source"]),
                )
                for entry in payload
            ]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise StorageCorrupt(f"unreadable categorizations file: {self._path.name}") from exc
        return {item.transaction_id: item for item in items}
