from datetime import date
from decimal import Decimal

from taxa.domain.transaction import RawTransaction, transactions_from_raw


def raw(payee: str = "Edeka", amount: str = "-5.00", day: int = 1) -> RawTransaction:
    return RawTransaction(
        booking_date=date(2025, 1, day),
        amount=Decimal(amount),
        payee=payee,
        reason="Einkauf",
    )


def test_ac01_15_identical_lines_get_increasing_occurrence_index() -> None:
    txs = transactions_from_raw([raw(), raw(), raw()], source_doc_id="doc1")
    assert len({t.id for t in txs}) == 3


def test_ac01_15_ids_are_stable_across_calls() -> None:
    first = transactions_from_raw([raw(), raw()], source_doc_id="doc1")
    second = transactions_from_raw([raw(), raw()], source_doc_id="doc2")
    assert [t.id for t in first] == [t.id for t in second]


def test_ac01_15_index_is_counted_per_group() -> None:
    txs = transactions_from_raw([raw("A"), raw("B"), raw("A")], source_doc_id="d")
    # A#0, B#0, A#1: B's id equals a fresh single-B import
    alone = transactions_from_raw([raw("B")], source_doc_id="d")
    assert txs[1].id == alone[0].id
    assert txs[0].id != txs[2].id


def test_ac01_15_sets_source_doc_and_currency_and_keeps_order() -> None:
    txs = transactions_from_raw([raw("A", day=3), raw("B", day=1)], source_doc_id="docX")
    assert [t.payee for t in txs] == ["A", "B"]
    assert {t.source_doc_id for t in txs} == {"docX"}
    assert {t.currency for t in txs} == {"EUR"}
