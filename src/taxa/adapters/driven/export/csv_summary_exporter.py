"""Writes the summary as a CSV that German Excel opens correctly."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from taxa.adapters.driven.private_fs import write_private_atomic
from taxa.application.dto import SummaryRow

HEADER = ["payee", "date", "amount", "reason", "currency", "source", "id"]
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_CENT = Decimal("0.01")


def guard_formula(text: str) -> str:
    """Neutralize spreadsheet formula injection in user-controlled text cells."""
    return f"'{text}" if text.startswith(_FORMULA_PREFIXES) else text


def german_amount(amount: Decimal) -> str:
    exponent = amount.as_tuple().exponent
    if isinstance(exponent, int) and exponent > -2:
        amount = amount.quantize(_CENT)
    return format(amount, "f").replace(".", ",")


class CsvSummaryExporter:
    def export(self, rows: Sequence[SummaryRow], destination: Path) -> None:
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
                    item.currency,
                    guard_formula(item.source),
                    item.transaction_id,
                ]
            )
        write_private_atomic(destination, b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8"))
