"""Pure parsing of German-formatted amounts and dates."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from taxa.domain.errors import InvalidAmount, InvalidDate

_CURRENCY = re.compile(r"(€|\bEUR\b)", re.IGNORECASE)
_NUMBER = re.compile(r"^(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?$")

_DATE_DOTTED = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})$")
_DATE_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def parse_german_amount(raw: str) -> Decimal:
    """Parse `1.234,56`, `-12,30`, `12,30-`, `12,30 S`, `5,00 H`, `€ 5,00` into a Decimal."""
    text = _CURRENCY.sub("", raw).strip()
    negative = False

    if text[-1:].upper() in {"S", "H"} and text[:-1].strip():
        negative = text[-1].upper() == "S"
        text = text[:-1].strip()

    if text.startswith(("-", "+")):
        negative = negative or text[0] == "-"
        text = text[1:].strip()
    elif text.endswith("-"):
        negative = True
        text = text[:-1].strip()

    if not _NUMBER.match(text):
        raise InvalidAmount(f"not a German amount: {raw!r}")

    try:
        value = Decimal(text.replace(".", "").replace(",", "."))
    except InvalidOperation as exc:  # pragma: no cover - guarded by regex
        raise InvalidAmount(f"not a German amount: {raw!r}") from exc
    return -value if negative else value


def parse_german_date(raw: str) -> date:
    """Parse `dd.mm.yyyy`, `dd.mm.yy` (20yy) or ISO `yyyy-mm-dd`."""
    text = raw.strip()
    try:
        if match := _DATE_DOTTED.match(text):
            day, month, year = match.groups()
            full_year = int(year) if len(year) == 4 else 2000 + int(year)
            return date(full_year, int(month), int(day))
        if match := _DATE_ISO.match(text):
            year, month, day = match.groups()
            return date(int(year), int(month), int(day))
    except ValueError as exc:
        raise InvalidDate(f"not a valid date: {raw!r}") from exc
    raise InvalidDate(f"not a recognised date format: {raw!r}")
