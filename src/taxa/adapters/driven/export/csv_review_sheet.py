"""The review sheet as a CSV the user edits in a spreadsheet (German Excel friendly)."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

from taxa.adapters.driven.export.csv_summary_exporter import german_amount, guard_formula
from taxa.adapters.driven.private_fs import write_private_atomic
from taxa.adapters.driven.text_encoding import decode_text
from taxa.application.dto import ReviewRow, ReviewSheetContents, RowEdit

HEADER = [
    "payee",
    "date",
    "amount",
    "reason",
    "category_id",
    "category_name",
    "llm_reason",
    "confidence",
    "status",
    "user_category_id",
    "id",
]
ID_PREFIX = "tx-"  # keeps spreadsheets from reading a hash like 12e45... as a number
_DELIMITERS = (";", ",")


def _whole_number(cell: str) -> int:
    """Accept `17`, `17,0`, `17.0` (spreadsheet notations); reject anything fractional."""
    try:
        number = Decimal(cell.strip().replace(",", "."))
    except InvalidOperation:
        raise ValueError(cell) from None
    if number != number.to_integral_value():
        raise ValueError(cell)
    return int(number)


class CsvReviewSheet:
    def write(self, rows: Sequence[ReviewRow], destination: Path) -> None:
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";", lineterminator="\n")
        writer.writerow(HEADER)
        for item in rows:
            writer.writerow(
                [
                    guard_formula(item.payee),
                    item.booking_date.strftime("%d.%m.%Y"),
                    german_amount(item.amount),
                    guard_formula(item.reason),
                    "" if item.category_id is None else item.category_id,
                    guard_formula(item.category_name),
                    guard_formula(item.llm_reason),
                    "" if item.confidence is None else f"{item.confidence:.2f}".replace(".", ","),
                    item.status,
                    "",
                    f"{ID_PREFIX}{item.transaction_id}",
                ]
            )
        write_private_atomic(destination, b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8"))

    def read(self, source: Path) -> ReviewSheetContents:
        try:
            text = decode_text(source.read_bytes())
        except OSError:
            return ReviewSheetContents(edits=[], errors=[f"cannot read {source.name}"])

        for delimiter in _DELIMITERS:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
            for header_index, header in enumerate(rows):
                names = [cell.strip().lower() for cell in header]
                if "user_category_id" in names and "id" in names:
                    return self._read_rows(rows, header_index, names)
        return ReviewSheetContents(
            edits=[],
            errors=["header row with the columns 'id' and 'user_category_id' not found"],
        )

    @staticmethod
    def _read_rows(
        rows: list[list[str]], header_index: int, names: list[str]
    ) -> ReviewSheetContents:
        def column(row: list[str], name: str) -> str:
            index = names.index(name) if name in names else -1
            return row[index].strip() if 0 <= index < len(row) else ""

        edits: list[RowEdit] = []
        errors: list[str] = []
        for line, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
            raw_id = column(row, "id").lstrip("'")
            if not raw_id:
                continue
            transaction_id = raw_id.removeprefix(ID_PREFIX)
            user_cell = column(row, "user_category_id")
            if user_cell:
                try:
                    wanted = _whole_number(user_cell)
                except ValueError:
                    errors.append(f"line {line}: user_category_id must be a whole number")
                    continue
                try:
                    current: int | None = _whole_number(column(row, "category_id"))
                except ValueError:
                    current = None
                if wanted == current:
                    edits.append(RowEdit(transaction_id, confirm=True))
                else:
                    edits.append(RowEdit(transaction_id, category_id=wanted))
            elif column(row, "status").lower() == "confirmed":
                edits.append(RowEdit(transaction_id, confirm=True))
        return ReviewSheetContents(edits=edits, errors=errors)
