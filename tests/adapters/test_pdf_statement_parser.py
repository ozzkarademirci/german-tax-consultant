from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from taxa.adapters.driven.parsing.pdf_statement_parser import PdfStatementParser
from taxa.domain.errors import DocumentNotFound, InvalidLLMOutput, NoTextLayer
from tests.fakes.memory import FakeLLM
from tests.support.pdfs import RECEIPT_LINES, make_text_pdf, make_textless_pdf

ANSWER: dict[str, Any] = {
    "transactions": [
        {
            "date": "2025-03-15",
            "amount": "-45.90",
            "currency": "EUR",
            "payee": "Muster Versicherung AG",
            "reason": "Beitrag Privathaftpflicht 03/2025",
        }
    ]
}


def test_ac03_1_supports_only_pdf() -> None:
    parser = PdfStatementParser(FakeLLM())

    assert parser.supports(Path("a.pdf")) and parser.supports(Path("A.PDF"))
    assert not parser.supports(Path("a.csv")) and not parser.supports(Path("a.pdf.txt"))


def test_ac03_10_real_pdf_to_transactions_end_to_end(tmp_path: Path) -> None:
    pdf = make_text_pdf(tmp_path / "avis.pdf", [RECEIPT_LINES])
    llm = FakeLLM(ANSWER)

    (tx,) = PdfStatementParser(llm).parse(pdf)

    assert (tx.booking_date, tx.amount, tx.payee) == (
        date(2025, 3, 15),
        Decimal("-45.90"),
        "Muster Versicherung AG",
    )
    prompt = llm.calls[0]["prompt"]
    assert "45,90 EUR" in prompt and "Faelligkeit: 15.03.2025" in prompt
    assert "[IBAN]" in prompt and "DE89" not in prompt


def test_ac03_10_text_extraction_errors_surface_without_calling_the_llm(tmp_path: Path) -> None:
    llm = FakeLLM()
    parser = PdfStatementParser(llm)

    with pytest.raises(NoTextLayer):
        parser.parse(make_textless_pdf(tmp_path / "scan.pdf"))
    with pytest.raises(DocumentNotFound):
        parser.parse(tmp_path / "missing.pdf")
    assert llm.calls == []


def test_ac03_10_invalid_model_output_surfaces_as_invalid_llm_output(tmp_path: Path) -> None:
    pdf = make_text_pdf(tmp_path / "avis.pdf", [RECEIPT_LINES])

    with pytest.raises(InvalidLLMOutput):
        PdfStatementParser(FakeLLM({"transactions": []}, {"transactions": []})).parse(pdf)
