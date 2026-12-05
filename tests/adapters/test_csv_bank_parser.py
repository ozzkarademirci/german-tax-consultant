from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from taxa.adapters.driven.parsing.csv_bank_parser import CsvBankParser
from taxa.domain.errors import DocumentNotFound, InvalidAmount, UnsupportedFormat

SPARKASSE = (
    '"Auftragskonto";"Buchungstag";"Valutadatum";"Buchungstext";"Verwendungszweck";'
    '"Beguenstigter/Zahlungspflichtiger";"Kontonummer/IBAN";"Betrag";"Waehrung"\n'
    '"DE00000000000000000000";"03.01.25";"04.01.25";"FOLGELASTSCHRIFT";"Beitrag Januar";'
    '"Muster Versicherung AG";"DE00111111111111111111";"-45,90";"EUR"\n'
    '"DE00000000000000000000";"15.01.25";"15.01.25";"GUTSCHRIFT";"Gehalt 01/2025";'
    '"Beispiel GmbH";"DE00222222222222222222";"2.500,00";"EUR"\n'
)


def write(tmp_path: Path, content: str | bytes, name: str = "s.csv") -> Path:
    path = tmp_path / name
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_bytes(content)
    return path


parser = CsvBankParser()


def test_ac02_1_supports_only_csv() -> None:
    assert parser.supports(Path("a.csv"))
    assert parser.supports(Path("A.CSV"))
    assert not parser.supports(Path("a.pdf"))
    assert not parser.supports(Path("a.csv.txt"))


def test_sparkasse_style_end_to_end(tmp_path: Path) -> None:
    rows = parser.parse(write(tmp_path, SPARKASSE))

    assert [(r.booking_date, r.amount, r.payee, r.reason, r.currency) for r in rows] == [
        (date(2025, 1, 3), Decimal("-45.90"), "Muster Versicherung AG", "Beitrag Januar", "EUR"),
        (date(2025, 1, 15), Decimal("2500.00"), "Beispiel GmbH", "Gehalt 01/2025", "EUR"),
    ]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_ac02_2_decodes_common_encodings(tmp_path: Path, encoding: str) -> None:
    content = (
        "Buchungstag;Verwendungszweck;Empfänger;Betrag\n01.02.2025;Straße 5;Müller Bäcker;-1,00\n"
    )
    (row,) = parser.parse(write(tmp_path, content.encode(encoding)))

    assert row.payee == "Müller Bäcker"
    assert row.reason == "Straße 5"


@pytest.mark.parametrize("delimiter", [";", ",", "\t"])
def test_ac02_3_delimiters(tmp_path: Path, delimiter: str) -> None:
    lines = [
        ["Buchungstag", "Verwendungszweck", "Empfänger", "Betrag"],
        ["01.02.2025", "Miete", "Vermieter", "-900,00" if delimiter != "," else '"-900,00"'],
    ]
    content = "\n".join(delimiter.join(cells) for cells in lines) + "\n"
    (row,) = parser.parse(write(tmp_path, content))

    assert row.amount == Decimal("-900.00")
    assert row.payee == "Vermieter"


def test_ac02_4_skips_preamble_before_header(tmp_path: Path) -> None:
    content = (
        '"Umsatzanzeige";"Datei erstellt am: 01.03.2025"\n'
        "\n"
        '"IBAN";"DE00000000000000000000"\n'
        "\n"
        "Buchung;Valuta;Auftraggeber/Empfänger;Buchungstext;Verwendungszweck;Betrag;Währung\n"
        "05.02.2025;05.02.2025;Stadtwerke;Lastschrift;Strom;-80,00;EUR\n"
    )
    (row,) = parser.parse(write(tmp_path, content))

    assert (row.booking_date, row.payee, row.reason, row.amount) == (
        date(2025, 2, 5),
        "Stadtwerke",
        "Strom",
        Decimal("-80.00"),
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("-1.234,56", "-1234.56"), ("0,99", "0.99"), ("+7,00", "7.00"), ("12,30-", "-12.30")],
)
def test_ac02_5_german_amounts(tmp_path: Path, raw: str, expected: str) -> None:
    content = f"Buchungstag;Betrag\n01.01.2025;{raw}\n"
    (row,) = parser.parse(write(tmp_path, content))

    assert row.amount == Decimal(expected)


def test_ac02_5_soll_haben_columns(tmp_path: Path) -> None:
    content = (
        "Buchungsdatum;Empfänger;Verwendungszweck;Soll;Haben\n"
        "01.03.2025;Shop;Kauf;19,99;\n"
        "02.03.2025;Arbeitgeber;Lohn;;3.000,00\n"
    )
    shop, salary = parser.parse(write(tmp_path, content))

    assert shop.amount == Decimal("-19.99")
    assert salary.amount == Decimal("3000.00")


def test_ac02_6_multiline_reason_is_preserved_and_squashed(tmp_path: Path) -> None:
    content = (
        "Buchungstag;Verwendungszweck;Empfänger;Betrag\n"
        '01.01.2025;"Zeile 1\nZeile 2   Ende";X;-1,00\n'
    )
    (row,) = parser.parse(write(tmp_path, content))

    assert row.reason == "Zeile 1 Zeile 2 Ende"


def test_ac02_7_booking_date_wins_over_value_date(tmp_path: Path) -> None:
    content = "Valuta;Buchungstag;Betrag\n05.01.2025;03.01.2025;-1,00\n"
    (row,) = parser.parse(write(tmp_path, content))

    assert row.booking_date == date(2025, 1, 3)


def test_ac02_7_value_date_used_when_no_booking_column(tmp_path: Path) -> None:
    content = "Wertstellung;Betrag\n05.01.2025;-1,00\n"
    (row,) = parser.parse(write(tmp_path, content))

    assert row.booking_date == date(2025, 1, 5)


def test_ac02_8_skips_blank_and_dateless_rows(tmp_path: Path) -> None:
    content = "Buchungstag;Empfänger;Betrag\n\n01.01.2025;A;-1,00\n;;\n;Summe;-1,00\n"
    rows = parser.parse(write(tmp_path, content))

    assert [r.payee for r in rows] == ["A"]


def test_ac02_9_bad_amount_names_the_line(tmp_path: Path) -> None:
    content = "Buchungstag;Empfänger;Betrag\n01.01.2025;A;-1,00\n02.01.2025;B;kaputt\n"

    with pytest.raises(InvalidAmount, match="line 3"):
        parser.parse(write(tmp_path, content))


def test_ac02_10_dkb_style_payer_and_recipient_columns(tmp_path: Path) -> None:
    content = (
        "Buchungsdatum;Wertstellung;Status;Zahlungspflichtige*r;Zahlungsempfänger*in;"
        "Verwendungszweck;Umsatztyp;IBAN;Betrag (€)\n"
        "10.03.2025;10.03.2025;Gebucht;Max Mustermann;Rewe Markt;Einkauf;Ausgang;DE00;-23,40\n"
        "11.03.2025;11.03.2025;Gebucht;Beispiel GmbH;Max Mustermann;Gehalt;Eingang;DE00;2.000,00\n"
    )
    spend, income = parser.parse(write(tmp_path, content))

    assert spend.payee == "Rewe Markt"
    assert income.payee == "Beispiel GmbH"


def test_ac02_10_first_non_empty_candidate_wins(tmp_path: Path) -> None:
    content = (
        "Buchungstag;Zahlungspflichtige*r;Zahlungsempfänger*in;Betrag\n10.03.2025;Ich;;-5,00\n"
    )
    (row,) = parser.parse(write(tmp_path, content))

    assert row.payee == "Ich"


def test_ac02_11_reason_falls_back_to_buchungstext(tmp_path: Path) -> None:
    content = (
        "Buchungstag;Buchungstext;Verwendungszweck;Empfänger;Betrag\n"
        "01.01.2025;Kartenzahlung;;Kiosk;-2,00\n"
    )
    (row,) = parser.parse(write(tmp_path, content))

    assert row.reason == "Kartenzahlung"


def test_ac02_12_currency_column_and_default(tmp_path: Path) -> None:
    with_currency = "Buchungstag;Betrag;Währung\n01.01.2025;-1,00;USD\n"
    without = "Buchungstag;Betrag\n01.01.2025;-1,00\n"

    assert parser.parse(write(tmp_path, with_currency, "a.csv"))[0].currency == "USD"
    assert parser.parse(write(tmp_path, without, "b.csv"))[0].currency == "EUR"


def test_ac02_13_unrecognised_header_is_unsupported_format(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedFormat, match="Buchungstag"):
        parser.parse(write(tmp_path, "foo;bar\n1;2\n"))


def test_ac02_13_empty_file_is_unsupported_format(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedFormat):
        parser.parse(write(tmp_path, ""))


def test_ac02_14_missing_file(tmp_path: Path) -> None:
    with pytest.raises(DocumentNotFound):
        parser.parse(tmp_path / "missing.csv")


def test_ac02_15_preserves_row_order(tmp_path: Path) -> None:
    content = "Buchungstag;Empfänger;Betrag\n05.01.2025;B;-1,00\n01.01.2025;A;-1,00\n"
    rows = parser.parse(write(tmp_path, content))

    assert [r.payee for r in rows] == ["B", "A"]


CREDIT_CARD = Path(__file__).parent.parent / "fixtures" / "credit_card_synthetic.csv"


def test_ac02_16_credit_card_export(tmp_path: Path) -> None:
    rows = parser.parse(CREDIT_CARD)

    assert [(r.booking_date, r.amount, r.currency, r.payee, r.reason) for r in rows] == [
        (
            date(2025, 1, 3),
            Decimal("-19.99"),
            "EUR",
            "EXAMPLE *STREAMING 0800000",
            "19,99 EUR, Kurs 1,000000",
        ),
        (
            date(2025, 1, 12),
            Decimal("-18.52"),
            "EUR",
            "SHOP *EXAMPLE CITY",
            "20,00 USD, Kurs 1,080000",
        ),
        (date(2025, 1, 16), Decimal("5.00"), "EUR", "ERSTATTUNG BEISPIELSHOP", ""),
        (date(2025, 1, 21), Decimal("-1234.56"), "EUR", "BEISPIEL REISEN GMBH", "Flug Berlin"),
    ]
    assert not any("1234 ****" in r.payee for r in rows)  # card holder column is not the payee
