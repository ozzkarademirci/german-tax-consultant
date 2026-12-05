"""Deterministic parser for German bank CSV exports (no LLM)."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from taxa.adapters.driven.text_encoding import decode_text
from taxa.domain.errors import (
    DocumentNotFound,
    InvalidAmount,
    TaxaError,
    UnsupportedFormat,
)
from taxa.domain.money import parse_german_amount, parse_german_date
from taxa.domain.transaction import RawTransaction

_DELIMITERS = (";", ",", "\t")

_BOOKING_DATE = {"buchungstag", "buchungsdatum", "buchung", "datum", "bookingdate", "date"}
_VALUE_DATE = {"valuta", "valutadatum", "wertstellung", "valuedate"}
# `buchungsbetrag` = amount in the account currency (card exports also list `originalbetrag`)
_AMOUNT = {"betrag", "umsatz", "amount", "betrageur", "buchungsbetrag"}
_DEBIT = {"soll"}
_CREDIT = {"haben"}
_REASON = {
    "verwendungszweck",
    "zweck",
    "beschreibung",
    "description",
    "transaktionsbeschreibungzusatz",
}
_REASON_FALLBACK = {"buchungstext", "umsatztyp"}
_CURRENCY = {"waehrung", "currency", "buchungswaehrung"}
# Payee columns: recipient (money out), payer (money in), or one combined column.
_PAYEE_RECIPIENT = {"empfaenger", "beguenstigter", "zahlungsempfaenger", "zahlungsempfaengerin"}
_PAYEE_PAYER = {
    "auftraggeber",
    "zahlungspflichtiger",
    "zahlungspflichtige",
    "zahlungspflichtigerin",
}
_PAYEE_COMBINED = {
    "beguenstigterzahlungspflichtiger",
    "auftraggeberempfaenger",
    "empfaengerauftraggeber",
    "name",
    "payee",
    "zahlungsbeteiligter",
    "namezahlungsbeteiligter",
    "transaktionsbeschreibung",
}

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _normalize(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.strip().lower().translate(_UMLAUTS))


def _squash(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True)
class _Columns:
    booking_date: int | None
    value_date: int | None
    amount: int | None
    debit: int | None
    credit: int | None
    reason: int | None
    reason_fallback: int | None
    currency: int | None
    payee_recipient: list[int]
    payee_payer: list[int]
    payee_combined: list[int]

    @property
    def date_index(self) -> int | None:
        return self.booking_date if self.booking_date is not None else self.value_date

    @property
    def is_usable(self) -> bool:
        has_amount = self.amount is not None or (self.debit is not None or self.credit is not None)
        return self.date_index is not None and has_amount


def _find_columns(header: list[str]) -> _Columns:
    normalized = [_normalize(cell) for cell in header]

    def first(names: set[str]) -> int | None:
        return next((i for i, n in enumerate(normalized) if n in names), None)

    def all_of(names: set[str]) -> list[int]:
        return [i for i, n in enumerate(normalized) if n in names]

    return _Columns(
        booking_date=first(_BOOKING_DATE),
        value_date=first(_VALUE_DATE),
        amount=first(_AMOUNT),
        debit=first(_DEBIT),
        credit=first(_CREDIT),
        reason=first(_REASON),
        reason_fallback=first(_REASON_FALLBACK),
        currency=first(_CURRENCY),
        payee_recipient=all_of(_PAYEE_RECIPIENT),
        payee_payer=all_of(_PAYEE_PAYER),
        payee_combined=all_of(_PAYEE_COMBINED),
    )


def _cell(row: list[str], index: int | None) -> str:
    if index is None or index >= len(row):
        return ""
    return row[index].strip()


class CsvBankParser:
    def supports(self, path: Path) -> bool:
        return path.suffix.lower() == ".csv"

    def parse(self, path: Path) -> list[RawTransaction]:
        try:
            text = decode_text(path.read_bytes())
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            raise DocumentNotFound(f"file not found or unreadable: {path.name}") from None

        for delimiter in _DELIMITERS:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
            for header_index, row in enumerate(rows):
                columns = _find_columns(row)
                if columns.is_usable:
                    return self._parse_rows(rows, header_index, columns)

        raise UnsupportedFormat(
            f"{path.name}: no header row found; expected columns such as "
            "Buchungstag, Betrag, Verwendungszweck, Empfänger"
        )

    def _parse_rows(
        self, rows: list[list[str]], header_index: int, columns: _Columns
    ) -> list[RawTransaction]:
        result: list[RawTransaction] = []
        # csv.reader gives record numbers, not physical lines; report the record number.
        for offset, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
            if not any(cell.strip() for cell in row):
                continue
            raw_date = _cell(row, columns.date_index)
            if not raw_date:
                continue
            try:
                result.append(self._parse_row(row, columns, raw_date))
            except TaxaError as exc:
                raise type(exc)(f"line {offset}: {exc}") from exc
        return result

    def _parse_row(self, row: list[str], columns: _Columns, raw_date: str) -> RawTransaction:
        booking_date = parse_german_date(raw_date)
        amount = self._amount(row, columns)
        reason = _squash(_cell(row, columns.reason)) or _squash(_cell(row, columns.reason_fallback))
        return RawTransaction(
            booking_date=booking_date,
            amount=amount,
            payee=self._payee(row, columns, amount),
            reason=reason,
            currency=_cell(row, columns.currency).upper() or "EUR",
        )

    @staticmethod
    def _amount(row: list[str], columns: _Columns) -> Decimal:
        if columns.amount is not None and _cell(row, columns.amount):
            return parse_german_amount(_cell(row, columns.amount))
        debit = _cell(row, columns.debit)
        credit = _cell(row, columns.credit)
        if debit:
            return -abs(parse_german_amount(debit))
        if credit:
            return abs(parse_german_amount(credit))
        raise InvalidAmount("row has a date but no amount")

    @staticmethod
    def _payee(row: list[str], columns: _Columns, amount: Decimal) -> str:
        if amount < 0:
            order = (columns.payee_recipient, columns.payee_combined, columns.payee_payer)
        else:
            order = (columns.payee_payer, columns.payee_combined, columns.payee_recipient)
        for group in order:
            for index in group:
                if value := _squash(_cell(row, index)):
                    return value
        return ""
