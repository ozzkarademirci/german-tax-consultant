from datetime import date
from decimal import Decimal

import pytest

from taxa.domain.errors import InvalidAmount, InvalidDate
from taxa.domain.money import parse_german_amount, parse_german_date


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.234,56", Decimal("1234.56")),
        ("12,30", Decimal("12.30")),
        ("0,05", Decimal("0.05")),
        ("-12,30", Decimal("-12.30")),
        ("12,30-", Decimal("-12.30")),
        ("12,30 S", Decimal("-12.30")),
        ("+5,00", Decimal("5.00")),
        ("5,00 H", Decimal("5.00")),
        ("5,00 EUR", Decimal("5.00")),
        ("€ 1.000,00", Decimal("1000.00")),
        ("  -1.234.567,89 ", Decimal("-1234567.89")),
        ("100", Decimal("100")),
    ],
)
def test_ac00_6_parses_german_amounts(raw: str, expected: Decimal) -> None:
    result = parse_german_amount(raw)
    assert result == expected
    assert isinstance(result, Decimal)


@pytest.mark.parametrize("raw", ["", "abc", "1,2,3", "12,34,56", "--5,00", "1.23.4"])
def test_ac00_6_rejects_invalid_amounts(raw: str) -> None:
    with pytest.raises(InvalidAmount):
        parse_german_amount(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("31.12.2025", date(2025, 12, 31)),
        ("01.02.25", date(2025, 2, 1)),
        ("2025-03-04", date(2025, 3, 4)),
        (" 04.03.2025 ", date(2025, 3, 4)),
    ],
)
def test_ac00_7_parses_dates(raw: str, expected: date) -> None:
    assert parse_german_date(raw) == expected


@pytest.mark.parametrize("raw", ["", "31.02.2025", "2025/03/04", "foo", "1.1"])
def test_ac00_7_rejects_invalid_dates(raw: str) -> None:
    with pytest.raises(InvalidDate):
        parse_german_date(raw)
