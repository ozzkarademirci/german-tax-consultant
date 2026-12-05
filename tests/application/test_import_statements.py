from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from taxa.application.dto import ImportRequest
from taxa.application.use_cases.import_statements import ImportStatements
from taxa.domain.errors import DocumentNotFound, TaxaError
from taxa.domain.transaction import RawTransaction
from tests.fakes.memory import FakeParser, InMemoryDocumentStore, InMemoryTransactionRepository


def raw(payee: str = "Edeka", day: int = 1, amount: str = "-5.00") -> RawTransaction:
    return RawTransaction(
        booking_date=date(2025, 1, day), amount=Decimal(amount), payee=payee, reason="Einkauf"
    )


def write(tmp_path: Path, name: str, content: bytes = b"data") -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


class Env:
    def __init__(self, *parsers: FakeParser) -> None:
        self.documents = InMemoryDocumentStore()
        self.transactions = InMemoryTransactionRepository()
        self.use_case = ImportStatements(
            parsers=list(parsers), documents=self.documents, transactions=self.transactions
        )

    def run(self, *paths: Path):  # type: ignore[no-untyped-def]
        return self.use_case.execute(ImportRequest(paths=list(paths)))


def test_ac01_1_imports_archives_and_stores(tmp_path: Path) -> None:
    env = Env(FakeParser(".csv", rows=[raw("A"), raw("B", day=2)]))
    file = write(tmp_path, "s.csv")

    result = env.run(file)

    (outcome,) = result.outcomes
    assert outcome.ok
    assert outcome.is_new_document is True
    assert outcome.new_transactions == 2
    assert outcome.duplicate_transactions == 0
    assert outcome.document_id is not None
    assert env.documents.get(outcome.document_id) is not None
    assert len(env.transactions.find()) == 2
    assert {t.source_doc_id for t in env.transactions.find()} == {outcome.document_id}


def test_ac01_2_reimport_creates_no_duplicates(tmp_path: Path) -> None:
    env = Env(FakeParser(".csv", rows=[raw("A"), raw("B", day=2)]))
    file = write(tmp_path, "s.csv")
    env.run(file)

    (outcome,) = env.run(file).outcomes

    assert outcome.is_new_document is False
    assert outcome.new_transactions == 0
    assert outcome.duplicate_transactions == 2
    assert len(env.documents.list_all()) == 1
    assert len(env.transactions.find()) == 2


def test_ac01_3_identical_lines_inside_one_statement_are_kept(tmp_path: Path) -> None:
    env = Env(FakeParser(".csv", rows=[raw("Kaffee"), raw("Kaffee"), raw("Kaffee")]))
    file = write(tmp_path, "s.csv")

    (outcome,) = env.run(file).outcomes
    assert outcome.new_transactions == 3

    (again,) = env.run(file).outcomes
    assert again.new_transactions == 0
    assert again.duplicate_transactions == 3


def test_ac01_4_overlapping_statements_store_shared_transactions_once(tmp_path: Path) -> None:
    rows_by_name = {
        "jan-feb.csv": [raw("A", day=1), raw("B", day=2)],
        "feb-mar.csv": [raw("B", day=2), raw("C", day=3)],
    }
    env = Env(FakeParser(".csv", rows=lambda p: rows_by_name[p.name]))

    first, second = env.run(
        write(tmp_path, "jan-feb.csv", b"1"), write(tmp_path, "feb-mar.csv", b"2")
    ).outcomes

    assert first.new_transactions == 2
    assert second.new_transactions == 1
    assert second.duplicate_transactions == 1
    assert len(env.transactions.find()) == 3


def test_ac01_5_unsupported_file_is_error_not_archived_and_batch_continues(
    tmp_path: Path,
) -> None:
    env = Env(FakeParser(".csv", rows=[raw()]))
    bad = write(tmp_path, "notes.txt")
    good = write(tmp_path, "s.csv")

    bad_outcome, good_outcome = env.run(bad, good).outcomes

    assert not bad_outcome.ok
    assert bad_outcome.error is not None and "notes.txt" in bad_outcome.error
    assert good_outcome.ok
    assert [d.name for d in env.documents.list_all()] == ["s.csv"]


def test_ac01_6_parser_error_means_nothing_archived_or_persisted(tmp_path: Path) -> None:
    env = Env(FakeParser(".csv", error=TaxaError("kaputt")))

    (outcome,) = env.run(write(tmp_path, "s.csv")).outcomes

    assert outcome.error == "kaputt"
    assert env.documents.list_all() == []
    assert env.transactions.find() == []


def test_ac01_7_missing_file_is_an_error_outcome(tmp_path: Path) -> None:
    env = Env(FakeParser(".csv", error=DocumentNotFound("file not found: gone.csv")))

    (outcome,) = env.run(tmp_path / "gone.csv").outcomes

    assert not outcome.ok
    assert "gone.csv" in (outcome.error or "")


def test_ac01_8_first_supporting_parser_wins(tmp_path: Path) -> None:
    first = FakeParser(".csv", rows=[raw("first")])
    second = FakeParser(".csv", rows=[raw("second")])
    env = Env(first, second)

    env.run(write(tmp_path, "s.csv"))

    assert len(first.parse_calls) == 1
    assert second.parse_calls == []
    assert [t.payee for t in env.transactions.find()] == ["first"]


def test_ac01_1_result_totals(tmp_path: Path) -> None:
    env = Env(FakeParser(".csv", rows=[raw("A")]))
    ok = write(tmp_path, "s.csv")
    bad = write(tmp_path, "x.txt", b"different content")

    result = env.run(ok, bad, ok)

    assert result.new_transactions == 1
    assert result.duplicate_transactions == 1
    assert result.failed == 1


def test_ac01_24_reimport_does_not_call_the_parser_again(tmp_path: Path) -> None:
    parser = FakeParser(".csv", rows=[raw("A"), raw("B", day=2)])
    env = Env(parser)
    file = write(tmp_path, "s.csv")
    env.run(file)
    assert len(parser.parse_calls) == 1

    (outcome,) = env.run(file).outcomes

    assert len(parser.parse_calls) == 1
    assert outcome.ok and outcome.is_new_document is False
    assert (outcome.new_transactions, outcome.duplicate_transactions) == (0, 2)
    assert outcome.document_id is not None


def test_ac01_24_changed_parser_output_cannot_create_duplicates(tmp_path: Path) -> None:
    outputs = iter([[raw("Muster AG")], [raw("Muster AG GmbH")]])  # LLM worded it differently
    env = Env(FakeParser(".pdf", rows=lambda _: next(outputs)))
    file = write(tmp_path, "receipt.pdf")

    env.run(file)
    env.run(file)

    assert len(env.transactions.find()) == 1


def test_ac01_25_archived_but_empty_document_is_parsed_again(tmp_path: Path) -> None:
    parser = FakeParser(".csv", rows=[raw("A")])
    env = Env(parser)
    file = write(tmp_path, "s.csv")
    env.documents.add(file)  # archived, but transactions were never saved

    (outcome,) = env.run(file).outcomes

    assert len(parser.parse_calls) == 1
    assert outcome.is_new_document is False
    assert outcome.new_transactions == 1
