from __future__ import annotations

import csv
import io
import shutil
import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from taxa.adapters.driving.cli.app import create_app
from taxa.bootstrap import build_app
from taxa.config import Settings

FIXTURE = Path(__file__).parent.parent / "fixtures" / "sparkasse_synthetic.csv"
runner = CliRunner()


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def app(data_dir: Path):  # type: ignore[no-untyped-def]
    settings = Settings(data_dir=data_dir)
    return create_app(
        app_factory=lambda: build_app(settings), exports_dir=lambda: data_dir / "exports"
    )


def read_csv(path: Path) -> list[list[str]]:
    text = path.read_bytes().decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))


def test_ac09_1_import_reports_counts_without_content(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["import", str(FIXTURE)])

    assert result.exit_code == 0, result.output
    assert "sparkasse_synthetic.csv" in result.output
    assert "5 new" in result.output
    # AC-00.4: no statement content (payees, reasons, amounts) is ever printed
    for secret in ("Muster Versicherung", "Haftpflicht", "Apotheke", "2.500,00", "DE0000"):
        assert secret not in result.output


def test_ac09_1_exit_code_1_when_any_file_fails_but_others_import(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bad = tmp_path / "notes.txt"
    bad.write_text("hello", encoding="utf-8")

    result = runner.invoke(app, ["import", str(bad), str(FIXTURE)])

    assert result.exit_code == 1
    assert "notes.txt" in result.output
    assert "5 new" in result.output


def test_ac09_2_import_without_files_is_usage_error(app) -> None:  # type: ignore[no-untyped-def]
    assert runner.invoke(app, ["import"]).exit_code == 2


def test_ac09_1_missing_file_is_reported_not_crashed(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["import", str(tmp_path / "gone.csv")])

    assert result.exit_code == 1
    assert "gone.csv" in result.output
    assert "Traceback" not in result.output


def test_ac09_3_docs_lists_archived_documents(app) -> None:  # type: ignore[no-untyped-def]
    runner.invoke(app, ["import", str(FIXTURE)])

    result = runner.invoke(app, ["docs"])

    assert result.exit_code == 0
    assert "sparkasse_synthetic.csv" in result.output


def test_ac09_3_docs_empty_archive_prints_hint(app) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["docs"])

    assert result.exit_code == 0
    assert "taxa import" in result.output


def test_ac09_4_summarize_writes_csv_to_given_path(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    runner.invoke(app, ["import", str(FIXTURE)])
    out = tmp_path / "summary.csv"

    result = runner.invoke(app, ["summarize", "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert "5 row" in result.output
    rows = read_csv(out)
    assert rows[0][:4] == ["payee", "date", "amount", "reason"]
    assert len(rows) == 6


def test_ac09_4_summarize_default_location_under_data_dir(app, data_dir: Path) -> None:  # type: ignore[no-untyped-def]
    runner.invoke(app, ["import", str(FIXTURE)])

    runner.invoke(app, ["summarize"])
    runner.invoke(app, ["summarize", "--year", "2025"])

    assert (data_dir / "exports" / "summary-all.csv").exists()
    assert (data_dir / "exports" / "summary-2025.csv").exists()


def test_ac09_5_summarize_year_filter(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    runner.invoke(app, ["import", str(FIXTURE)])
    out = tmp_path / "s2025.csv"

    runner.invoke(app, ["summarize", "--year", "2025", "-o", str(out)])

    rows = read_csv(out)
    assert len(rows) == 5  # header + 4 transactions of 2025
    assert all(r[1].endswith(".2025") for r in rows[1:])


def test_ac09_6_help_has_disclaimer(app) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["--help"])

    assert "not tax advice" in result.output.lower()


def test_ac09_8_end_to_end_content_and_order(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    runner.invoke(app, ["import", str(FIXTURE)])
    out = tmp_path / "summary.csv"

    runner.invoke(app, ["summarize", "-o", str(out)])

    rows = read_csv(out)
    assert [(r[0], r[1], r[2], r[3]) for r in rows[1:]] == [
        ("Muster Versicherung AG", "20.01.2024", "-12,90", "Beitrag Dezember"),
        ("Muster Versicherung AG", "03.01.2025", "-12,90", "Beitrag Haftpflicht Januar"),
        ("Beispiel Apotheke", "10.01.2025", "-23,45", "Rezept Nr 4711"),
        ("Beispiel GmbH", "15.01.2025", "2500,00", "Gehalt 01/2025"),
        ("Muster Versicherung AG", "20.02.2025", "-12,90", "Beitrag Haftpflicht Februar"),
    ]
    assert {r[5] for r in rows[1:]} == {"sparkasse_synthetic.csv"}


def test_ac00_2_reimport_is_idempotent(app, data_dir: Path, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    copy = tmp_path / "renamed-copy.csv"
    shutil.copy(FIXTURE, copy)
    runner.invoke(app, ["import", str(FIXTURE)])

    second = runner.invoke(app, ["import", str(FIXTURE), str(copy)])

    assert second.exit_code == 0
    assert "0 new" in second.output
    assert "5 duplicate" in second.output
    out = tmp_path / "summary.csv"
    runner.invoke(app, ["summarize", "-o", str(out)])
    assert len(read_csv(out)) == 6
    assert len(list((data_dir / "documents").rglob("*.csv"))) == 1


def test_ac00_3_data_dir_and_files_are_private(app, data_dir: Path) -> None:  # type: ignore[no-untyped-def]
    runner.invoke(app, ["import", str(FIXTURE)])
    runner.invoke(app, ["summarize"])

    assert stat.S_IMODE(data_dir.stat().st_mode) == 0o700
    for path in data_dir.rglob("*"):
        expected = 0o700 if path.is_dir() else 0o600
        assert stat.S_IMODE(path.stat().st_mode) == expected, path


# ------------------------------------------------------------------- serve (spec 11)


def _serve_cli(calls: list[tuple[str, int]]):  # type: ignore[no-untyped-def]
    from taxa.adapters.driving.cli.app import create_app

    return create_app(
        app_factory=lambda: None,  # type: ignore[arg-type,return-value]
        exports_dir=lambda: Path("."),
        serve=lambda host, port: calls.append((host, port)),
    )


def test_ac11_12_serve_defaults_to_loopback_without_warning() -> None:
    calls: list[tuple[str, int]] = []

    result = CliRunner().invoke(_serve_cli(calls), ["serve"])

    assert result.exit_code == 0 and calls == [("127.0.0.1", 8000)]
    assert "no login" not in result.output


def test_ac11_12_serve_warns_when_exposed_to_the_network() -> None:
    calls: list[tuple[str, int]] = []

    result = CliRunner().invoke(_serve_cli(calls), ["serve", "--host", "0.0.0.0", "--port", "9000"])

    assert calls == [("0.0.0.0", 9000)]
    assert "no login" in result.output and "trusted home network" in result.output
