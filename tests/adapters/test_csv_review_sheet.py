from __future__ import annotations

import csv
import io
import stat
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from taxa.adapters.driven.export.csv_review_sheet import HEADER, CsvReviewSheet
from taxa.application.dto import ReviewRow, RowEdit

TX = "ab12" * 16


def row(
    payee: str = "Muster AG",
    category_id: int | None = 13,
    status: str = "proposed",
    confidence: float | None = 0.85,
    llm_reason: str = "Beitrag zur Versicherung",
    tx_id: str = TX,
) -> ReviewRow:
    return ReviewRow(
        transaction_id=tx_id,
        payee=payee,
        booking_date=date(2025, 3, 4),
        amount=Decimal("-45.90"),
        reason="Beitrag",
        category_id=category_id,
        category_name="Krankenversicherung" if category_id is not None else "",
        llm_reason=llm_reason,
        confidence=confidence,
        status=status,
    )


sheet = CsvReviewSheet()


def write_rows(tmp_path: Path, *rows: ReviewRow) -> Path:
    destination = tmp_path / "sub" / "review.csv"
    sheet.write(list(rows), destination)
    return destination


def read_back(path: Path) -> list[list[str]]:
    return list(
        csv.reader(io.StringIO(path.read_bytes().decode("utf-8-sig"), newline=""), delimiter=";")
    )


def sheet_text(*lines: str) -> str:
    return "\n".join(lines) + "\n"


HEAD = ";".join(HEADER)


def test_ac07_7_header_and_german_formats(tmp_path: Path) -> None:
    rows = read_back(write_rows(tmp_path, row()))

    assert rows[0] == [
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
    assert rows[1] == [
        "Muster AG",
        "04.03.2025",
        "-45,90",
        "Beitrag",
        "13",
        "Krankenversicherung",
        "Beitrag zur Versicherung",
        "0,85",
        "proposed",
        "",
        f"tx-{TX}",
    ]


def test_ac07_7_uncategorized_row_has_empty_category_fields(tmp_path: Path) -> None:
    rows = read_back(
        write_rows(
            tmp_path, row(category_id=None, status="uncategorized", confidence=None, llm_reason="")
        )
    )

    assert rows[1][4:10] == ["", "", "", "", "uncategorized", ""]


def test_ac07_7_encoding_delimiter_guard_and_permissions(tmp_path: Path) -> None:
    path = write_rows(tmp_path, row(payee="=EVIL()", llm_reason='-sneaky; "quoted"'))

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    rows = read_back(path)
    assert rows[1][0] == "'=EVIL()"
    assert rows[1][6] == '\'-sneaky; "quoted"'
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_ac07_8_edit_confirm_and_ignore_rules(tmp_path: Path) -> None:
    ids = [f"{n:064x}" for n in range(1, 6)]
    path = tmp_path / "r.csv"
    path.write_text(
        sheet_text(
            HEAD,
            f"A;04.03.2025;-1,00;r;13;K;x;0,9;proposed;0;tx-{ids[0]}",  # differs -> edit
            f"B;04.03.2025;-1,00;r;13;K;x;0,9;proposed;13;tx-{ids[1]}",  # same -> confirm
            f"C;04.03.2025;-1,00;r;13;K;x;0,9;confirmed;;tx-{ids[2]}",  # status only
            f"D;04.03.2025;-1,00;r;13;K;x;0,9;proposed;;tx-{ids[3]}",  # nothing -> no edit
            f"E;04.03.2025;-1,00;;;;;;uncategorized;17;tx-{ids[4]}",  # edit without category
        ),
        encoding="utf-8",
    )

    contents = sheet.read(path)

    assert list(contents.errors) == []
    assert list(contents.edits) == [
        RowEdit(ids[0], category_id=0),
        RowEdit(ids[1], confirm=True),
        RowEdit(ids[2], confirm=True),
        RowEdit(ids[4], category_id=17),
    ]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
@pytest.mark.parametrize("delimiter", [";", ","])
def test_ac07_9_tolerates_spreadsheet_resaves(
    tmp_path: Path, encoding: str, delimiter: str
) -> None:
    head = delimiter.join(HEADER)
    line = delimiter.join(
        [
            "Müller Bäcker",
            "04.03.2025",
            "-1,00" if delimiter == ";" else '"-1,00"',
            "Brötchen",
            "13",
            "K",
            "x",
            "0,9" if delimiter == ";" else '"0,9"',
            "proposed",
            "17",
            f"tx-{TX}",
        ]
    )
    path = tmp_path / "r.csv"
    path.write_bytes(sheet_text(head, line).encode(encoding))

    contents = sheet.read(path)

    assert list(contents.edits) == [RowEdit(TX, category_id=17)]


def test_ac07_9_ids_without_prefix_or_with_quote_guard_are_accepted(tmp_path: Path) -> None:
    path = tmp_path / "r.csv"
    path.write_text(
        sheet_text(
            HEAD,
            f"A;d;1;r;13;K;x;0,9;proposed;17;{TX}",
            f"B;d;1;r;13;K;x;0,9;proposed;17;'tx-{'cd' * 32}",
        ),
        encoding="utf-8",
    )

    assert [e.transaction_id for e in sheet.read(path).edits] == [TX, "cd" * 32]


@pytest.mark.parametrize("cell", ["17", "17,0", "17.0", " 17 "])
def test_ac07_9_whole_numbers_in_spreadsheet_notation(tmp_path: Path, cell: str) -> None:
    path = tmp_path / "r.csv"
    path.write_text(
        sheet_text(HEAD, f'A;d;1;r;13;K;x;0,9;proposed;"{cell}";tx-{TX}'), encoding="utf-8"
    )

    assert list(sheet.read(path).edits) == [RowEdit(TX, category_id=17)]


def test_ac07_10_bad_user_category_is_a_row_error_and_other_rows_survive(tmp_path: Path) -> None:
    path = tmp_path / "r.csv"
    path.write_text(
        sheet_text(
            HEAD,
            f"A;d;1;r;13;K;x;0,9;proposed;abc;tx-{'11' * 32}",
            f"B;d;1;r;13;K;x;0,9;proposed;17,5;tx-{'22' * 32}",
            f"C;d;1;r;13;K;x;0,9;proposed;17;tx-{'33' * 32}",
        ),
        encoding="utf-8",
    )

    contents = sheet.read(path)

    assert [e.transaction_id for e in contents.edits] == ["33" * 32]
    assert len(contents.errors) == 2
    assert contents.errors[0].startswith("line 2") and contents.errors[1].startswith("line 3")


def test_ac07_10_unknown_header_is_a_file_error(tmp_path: Path) -> None:
    path = tmp_path / "r.csv"
    path.write_text("foo;bar\n1;2\n", encoding="utf-8")

    contents = sheet.read(path)

    assert list(contents.edits) == []
    assert len(contents.errors) == 1 and "user_category_id" in contents.errors[0]


def test_ac07_10_missing_file_is_a_file_error(tmp_path: Path) -> None:
    contents = sheet.read(tmp_path / "gone.csv")

    assert list(contents.edits) == [] and len(contents.errors) == 1


def test_ac07_10_rows_without_id_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "r.csv"
    path.write_text(
        sheet_text(HEAD, "A;d;1;r;13;K;x;0,9;proposed;17;", ";;;;;;;;;;"), encoding="utf-8"
    )

    contents = sheet.read(path)

    assert list(contents.edits) == [] and list(contents.errors) == []


def test_ac07_7_and_ac07_8_roundtrip_through_a_spreadsheet_edit(tmp_path: Path) -> None:
    path = write_rows(tmp_path, row(), row(payee="Other", tx_id="cd" * 32, category_id=17))
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    lines[2] = lines[2].replace(";;tx-", ";0;tx-")  # user types 0 into user_category_id of row 2
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    assert list(sheet.read(path).edits) == [RowEdit("cd" * 32, category_id=0)]
