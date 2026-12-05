from __future__ import annotations

import csv
import io
import stat
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from taxa.adapters.driven.export.csv_summary_exporter import CsvSummaryExporter
from taxa.application.dto import SummaryRow


def row(
    payee: str = "Muster AG",
    amount: str = "-45.90",
    reason: str = "Beitrag",
    source: str = "s.csv",
    when: date = date(2025, 1, 3),
) -> SummaryRow:
    return SummaryRow(
        transaction_id="id1",
        payee=payee,
        booking_date=when,
        amount=Decimal(amount),
        currency="EUR",
        reason=reason,
        source=source,
    )


def export(tmp_path: Path, *rows: SummaryRow) -> Path:
    destination = tmp_path / "out" / "summary.csv"
    CsvSummaryExporter().export(list(rows), destination)
    return destination


def read_rows(path: Path) -> list[list[str]]:
    text = path.read_bytes().decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))


def test_ac04_6_header(tmp_path: Path) -> None:
    rows = read_rows(export(tmp_path, row()))

    assert rows[0] == ["payee", "date", "amount", "reason", "currency", "source", "id"]


def test_ac04_6_empty_summary_still_has_header(tmp_path: Path) -> None:
    assert len(read_rows(export(tmp_path))) == 1


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("-45.90", "-45,90"), ("1234.5", "1234,50"), ("100", "100,00"), ("0.005", "0,005")],
)
def test_ac04_7_german_amount_and_date(tmp_path: Path, amount: str, expected: str) -> None:
    rows = read_rows(export(tmp_path, row(amount=amount, when=date(2025, 3, 4))))

    assert rows[1][1] == "04.03.2025"
    assert rows[1][2] == expected


def test_ac04_8_utf8_bom_semicolon_and_quoting(tmp_path: Path) -> None:
    path = export(tmp_path, row(payee='Müller; "Söhne"', reason="a;b"))

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    rows = read_rows(path)
    assert rows[1][0] == 'Müller; "Söhne"'
    assert rows[1][3] == "a;b"


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_ac04_9_formula_injection_guard(tmp_path: Path, prefix: str) -> None:
    rows = read_rows(
        export(tmp_path, row(payee=f"{prefix}CMD()", reason=f"{prefix}x", source=f"{prefix}s"))
    )

    assert rows[1][0] == f"'{prefix}CMD()"
    assert rows[1][3] == f"'{prefix}x"
    assert rows[1][5] == f"'{prefix}s"


def test_ac04_9_amount_column_is_never_altered(tmp_path: Path) -> None:
    rows = read_rows(export(tmp_path, row(amount="-5.00")))

    assert rows[1][2] == "-5,00"


def test_ac04_9_harmless_text_is_untouched(tmp_path: Path) -> None:
    rows = read_rows(export(tmp_path, row(payee="Rewe", reason="Einkauf - Obst")))

    assert (rows[1][0], rows[1][3]) == ("Rewe", "Einkauf - Obst")


def test_ac04_10_private_file_and_parent_creation(tmp_path: Path) -> None:
    path = export(tmp_path, row())

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.parent.name == "out"
