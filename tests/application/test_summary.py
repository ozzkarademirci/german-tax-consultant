from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from taxa.application.dto import ExportSummaryRequest, SummaryRequest
from taxa.application.use_cases.build_summary import BuildSummary
from taxa.application.use_cases.export_summary import ExportSummary
from taxa.domain.transaction import Transaction
from tests.fakes.memory import (
    InMemoryDocumentStore,
    InMemoryTransactionRepository,
    RecordingSummaryExporter,
)


def tx(payee: str, when: date, doc: str, amount: str = "-10.00") -> Transaction:
    return Transaction.create(
        booking_date=when,
        amount=Decimal(amount),
        payee=payee,
        reason="Grund",
        occurrence_index=0,
        currency="EUR",
        source_doc_id=doc,
    )


def setup(tmp_path: Path) -> tuple[BuildSummary, InMemoryTransactionRepository, str]:
    documents = InMemoryDocumentStore()
    source = tmp_path / "bank-2025.csv"
    source.write_bytes(b"content")
    doc_id = documents.add(source).document.id
    repo = InMemoryTransactionRepository()
    return BuildSummary(transactions=repo, documents=documents), repo, doc_id


def test_ac04_1_rows_have_all_fields_sorted_by_date(tmp_path: Path) -> None:
    build, repo, doc = setup(tmp_path)
    late = tx("Spät", date(2025, 5, 1), doc, "-2.50")
    early = tx("Früh", date(2025, 1, 1), doc, "100.00")
    repo.add_many([late, early])

    rows = build.execute(SummaryRequest()).rows

    assert [r.payee for r in rows] == ["Früh", "Spät"]
    first = rows[0]
    assert first.transaction_id == early.id
    assert first.booking_date == date(2025, 1, 1)
    assert first.amount == Decimal("100.00")
    assert first.currency == "EUR"
    assert first.reason == "Grund"
    assert first.source == "bank-2025.csv"


def test_ac04_2_year_filter(tmp_path: Path) -> None:
    build, repo, doc = setup(tmp_path)
    repo.add_many([tx("alt", date(2024, 12, 31), doc), tx("neu", date(2025, 1, 1), doc)])

    assert [r.payee for r in build.execute(SummaryRequest(year=2025)).rows] == ["neu"]


def test_ac04_3_no_year_returns_everything(tmp_path: Path) -> None:
    build, repo, doc = setup(tmp_path)
    repo.add_many([tx("alt", date(2024, 12, 31), doc), tx("neu", date(2025, 1, 1), doc)])

    assert len(build.execute(SummaryRequest()).rows) == 2


def test_ac04_4_unknown_source_document_gives_empty_source(tmp_path: Path) -> None:
    build, repo, _ = setup(tmp_path)
    repo.add_many([tx("orphan", date(2025, 1, 1), "no-such-doc")])

    (row,) = build.execute(SummaryRequest()).rows

    assert row.source == ""


def test_ac04_5_export_writes_rows_through_port(tmp_path: Path) -> None:
    build, repo, doc = setup(tmp_path)
    repo.add_many([tx("A", date(2025, 1, 1), doc), tx("B", date(2024, 1, 1), doc)])
    exporter = RecordingSummaryExporter()
    destination = tmp_path / "summary.csv"

    result = ExportSummary(build_summary=build, exporter=exporter).execute(
        ExportSummaryRequest(destination=destination, year=2025)
    )

    assert result.rows_written == 1
    assert result.destination == destination
    ((rows, written_to),) = exporter.exports
    assert [r.payee for r in rows] == ["A"]
    assert written_to == destination
