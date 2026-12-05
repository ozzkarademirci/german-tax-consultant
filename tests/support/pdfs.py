"""Builds small synthetic PDFs for tests (never real documents)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def make_text_pdf(path: Path, pages: Sequence[Sequence[str]]) -> Path:
    pdf = canvas.Canvas(str(path), pagesize=A4)
    _, height = A4
    for lines in pages:
        for number, line in enumerate(lines):
            pdf.drawString(60, height - 80 - number * 16, line)
        pdf.showPage()
    pdf.save()
    return path


def make_textless_pdf(path: Path, pages: int = 1) -> Path:
    """A PDF with graphics only, like a scan without a text layer."""
    pdf = canvas.Canvas(str(path), pagesize=A4)
    for _ in range(pages):
        pdf.rect(60, 600, 200, 100, fill=1)
        pdf.showPage()
    pdf.save()
    return path


RECEIPT_LINES = [
    "Zahlungsavis",
    "Betrag: 45,90 EUR",
    "Faelligkeit: 15.03.2025  Erstellt: 01.03.2025",
    "Empfaenger: Muster Versicherung AG",
    "Verwendungszweck: Beitrag Privathaftpflicht 03/2025",
    "IBAN: DE89370400440532013000",
]
