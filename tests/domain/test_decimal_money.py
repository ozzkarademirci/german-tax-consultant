from decimal import Decimal

from taxa.domain.money import parse_german_amount


def test_ac00_1_money_is_decimal_never_float() -> None:
    value = parse_german_amount("0,10") + parse_german_amount("0,20")

    assert isinstance(value, Decimal)
    assert value == Decimal("0.30")  # would be 0.30000000000000004 with floats
