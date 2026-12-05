from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from taxa.adapters.driven.parsing.llm_transaction_extractor import LlmTransactionExtractor
from taxa.domain.errors import InvalidLLMOutput, LLMUnavailable
from tests.fakes.memory import FakeLLM

RECEIPT = (
    "Zahlungsavis\nBetrag: 45,90 EUR\nFaelligkeit: 15.03.2025 Erstellt: 01.03.2025\n"
    "Empfaenger: Muster Versicherung AG\nIBAN: DE89 3704 0044 0532 0130 00"
)


def entry(**overrides: Any) -> dict[str, Any]:
    base = {
        "date": "2025-03-15",
        "amount": "-45.90",
        "currency": "EUR",
        "payee": "Muster Versicherung AG",
        "reason": "Beitrag Privathaftpflicht 03/2025",
    }
    return {**base, **overrides}


def answer(*entries: Any) -> dict[str, Any]:
    return {"transactions": list(entries)}


def extract(llm: FakeLLM, *pages: str, max_chars: int = 12000):  # type: ignore[no-untyped-def]
    return LlmTransactionExtractor(llm, max_chars=max_chars).extract(list(pages) or [RECEIPT])


def test_ac03_4_prompt_has_the_text_with_masked_ibans_and_rules() -> None:
    llm = FakeLLM(answer(entry()))
    extract(llm)

    call = llm.calls[0]
    assert "45,90 EUR" in call["prompt"] and "Muster Versicherung AG" in call["prompt"]
    assert "[IBAN]" in call["prompt"]
    assert "3704" not in call["prompt"] and "0532" not in call["prompt"]
    system = call["system"]
    assert "JSON" in system and "YYYY-MM-DD" in system
    assert "negative" in system and "positive" in system
    assert "due" in system.lower() and "account holder" in system.lower()
    assert call["schema"]["required"] == ["transactions"]


def test_ac03_5_valid_answer_becomes_raw_transactions() -> None:
    result = extract(
        FakeLLM(
            answer(
                entry(),
                entry(date="16.03.2025", amount="+12,50", payee="  A   B ", reason=" x  y "),
            )
        )
    )

    assert [(r.booking_date, r.amount, r.currency, r.payee, r.reason) for r in result] == [
        (
            date(2025, 3, 15),
            Decimal("-45.90"),
            "EUR",
            "Muster Versicherung AG",
            "Beitrag Privathaftpflicht 03/2025",
        ),
        (date(2025, 3, 16), Decimal("12.50"), "EUR", "A B", "x y"),
    ]


@pytest.mark.parametrize(
    ("raw_amount", "expected"),
    [
        ("-45.90", "-45.90"),
        ("45", "45"),
        (12.5, "12.5"),
        (-3, "-3"),
        ("1.234,56", "1234.56"),
        ("-12,30", "-12.30"),
    ],
)
def test_ac03_5_amount_notations(raw_amount: Any, expected: str) -> None:
    (tx,) = extract(FakeLLM(answer(entry(amount=raw_amount))))

    assert tx.amount == Decimal(expected)
    assert isinstance(tx.amount, Decimal)


@pytest.mark.parametrize(
    ("currency", "expected"),
    [("usd", "USD"), ("EUR", "EUR"), (None, "EUR"), ("euro", "EUR"), ("", "EUR"), (5, "EUR")],
)
def test_ac03_5_currency_normalisation(currency: Any, expected: str) -> None:
    (tx,) = extract(FakeLLM(answer(entry(currency=currency))))

    assert tx.currency == expected


def test_ac03_5_currency_may_be_omitted() -> None:
    item = entry()
    del item["currency"]

    (tx,) = extract(FakeLLM(answer(item)))

    assert tx.currency == "EUR"


def _without(key: str) -> dict[str, Any]:
    item = entry()
    del item[key]
    return item


INVALID_ANSWERS = [
    pytest.param(answer(entry(date="31.02.2025")), id="impossible-date"),
    pytest.param(answer(entry(date="bald")), id="garbage-date"),
    pytest.param(answer(entry(date=20250315)), id="date-not-string"),
    pytest.param(answer(_without("date")), id="missing-date"),
    pytest.param(answer(entry(amount="viel")), id="garbage-amount"),
    pytest.param(answer(entry(amount=True)), id="bool-amount"),
    pytest.param(answer(entry(amount=None)), id="null-amount"),
    pytest.param(answer(_without("amount")), id="missing-amount"),
    pytest.param(answer(entry(payee=None)), id="null-payee"),
    pytest.param(answer(_without("payee")), id="missing-payee"),
    pytest.param(answer(entry(reason=5)), id="reason-not-string"),
    pytest.param(answer("text"), id="item-not-dict"),
    pytest.param({"transactions": "nope"}, id="not-a-list"),
    pytest.param({"foo": []}, id="wrong-key"),
    pytest.param(answer(), id="no-transactions"),
    pytest.param(answer(entry(), entry(amount="viel")), id="one-bad-item-spoils-the-batch"),
]


@pytest.mark.parametrize("bad", INVALID_ANSWERS)
def test_ac03_6_invalid_answer_is_retried_once(bad: dict[str, Any]) -> None:
    llm = FakeLLM(bad, answer(entry(payee="Zweiter Versuch")))

    (tx,) = extract(llm)

    assert tx.payee == "Zweiter Versuch"
    assert len(llm.calls) == 2
    assert llm.calls[0]["prompt"] == llm.calls[1]["prompt"]


@pytest.mark.parametrize("bad", INVALID_ANSWERS)
def test_ac03_6_still_invalid_raises_without_document_content(bad: dict[str, Any]) -> None:
    with pytest.raises(InvalidLLMOutput) as excinfo:
        extract(FakeLLM(bad, bad))

    message = str(excinfo.value)
    assert "Muster" not in message and "45" not in message and "DE89" not in message


def test_ac03_6_non_json_answers_count_as_invalid() -> None:
    llm = FakeLLM(InvalidLLMOutput("nope"), answer(entry()))

    assert len(extract(llm)) == 1
    assert len(llm.calls) == 2

    with pytest.raises(InvalidLLMOutput):
        extract(FakeLLM(InvalidLLMOutput("a"), InvalidLLMOutput("b")))


def test_ac03_7_llm_unavailable_propagates() -> None:
    with pytest.raises(LLMUnavailable, match="down"):
        extract(FakeLLM(LLMUnavailable("ollama is down")))


def test_ac03_8_ibans_in_the_answer_are_masked() -> None:
    (tx,) = extract(
        FakeLLM(
            answer(
                entry(
                    payee="Muster DE89370400440532013000",
                    reason="IBAN DE89 3704 0044 0532 0130 00 Beitrag",
                )
            )
        )
    )

    assert "DE89" not in tx.payee + tx.reason
    assert tx.payee == "Muster [IBAN]"
    assert tx.reason == "IBAN [IBAN] Beitrag"


def test_ac03_9_small_pages_share_one_call_and_large_ones_are_split() -> None:
    small = FakeLLM(answer(entry()))
    extract(small, "a" * 400, "b" * 400, max_chars=1000)
    assert len(small.calls) == 1
    assert "a" * 400 in small.calls[0]["prompt"] and "b" * 400 in small.calls[0]["prompt"]

    large = FakeLLM(answer(entry(payee="P1")), answer(entry(payee="P2")), answer(entry(payee="P3")))
    result = extract(large, "a" * 600, "b" * 600, "c" * 600, max_chars=1000)
    assert [r.payee for r in result] == ["P1", "P2", "P3"]
    assert len(large.calls) == 3


def test_ac03_9_chunks_without_a_payment_are_fine_if_another_has_one() -> None:
    llm = FakeLLM(answer(entry()), answer())

    result = extract(llm, "a" * 600, "AGB und Hinweise " * 30, max_chars=1000)

    assert len(result) == 1
    assert len(llm.calls) == 2  # an empty chunk is not retried when there are several chunks


def test_ac03_9_oversized_single_page_is_truncated() -> None:
    llm = FakeLLM(answer(entry()))

    extract(llm, "x" * 5000, max_chars=1000)

    assert "x" * 1001 not in llm.calls[0]["prompt"]
    assert "x" * 1000 in llm.calls[0]["prompt"]


def test_ac03_9_blank_pages_are_not_sent() -> None:
    llm = FakeLLM(answer(entry()))

    extract(llm, "   ", RECEIPT, "")

    assert len(llm.calls) == 1
