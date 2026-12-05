from __future__ import annotations

from pathlib import Path

import pytest

from taxa.adapters.driven.parsing.pdfplumber_text_extractor import PdfplumberTextExtractor
from taxa.domain.errors import DocumentNotFound, NoTextLayer, UnsupportedFormat
from tests.support.pdfs import RECEIPT_LINES, make_text_pdf, make_textless_pdf

extractor = PdfplumberTextExtractor()


def test_ac03_2_extracts_text_of_every_page(tmp_path: Path) -> None:
    pdf = make_text_pdf(tmp_path / "r.pdf", [RECEIPT_LINES, ["Seite zwei", "Müller Bäckerei"]])

    pages = extractor.extract_pages(pdf)

    assert len(pages) == 2
    assert "45,90 EUR" in pages[0] and "Muster Versicherung AG" in pages[0]
    assert "Müller Bäckerei" in pages[1]


def test_ac03_2_blank_page_among_text_pages_is_kept_as_empty_text(tmp_path: Path) -> None:
    pdf = make_text_pdf(tmp_path / "r.pdf", [RECEIPT_LINES, []])

    pages = extractor.extract_pages(pdf)

    assert len(pages) == 2 and pages[1].strip() == ""


def test_ac03_2_pdf_without_text_layer_raises_no_text_layer(tmp_path: Path) -> None:
    pdf = make_textless_pdf(tmp_path / "scan.pdf", pages=2)

    with pytest.raises(NoTextLayer, match="scanned"):
        extractor.extract_pages(pdf)


def test_ac03_3_corrupt_file_is_unsupported_format(tmp_path: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"this is not a pdf")

    with pytest.raises(UnsupportedFormat):
        extractor.extract_pages(bad)


def test_ac03_3_empty_file_is_unsupported_format(tmp_path: Path) -> None:
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")

    with pytest.raises(UnsupportedFormat):
        extractor.extract_pages(empty)


def test_ac03_3_missing_file(tmp_path: Path) -> None:
    with pytest.raises(DocumentNotFound):
        extractor.extract_pages(tmp_path / "missing.pdf")
