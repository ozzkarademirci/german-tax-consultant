from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from taxa.adapters.driving.cli.app import create_app
from taxa.bootstrap import build_app
from taxa.config import Settings
from tests.fakes.memory import FakeLLM
from tests.support.pdfs import RECEIPT_LINES, make_text_pdf, make_textless_pdf

runner = CliRunner()


def answer(payee: str = "Muster Versicherung AG") -> dict[str, Any]:
    return {
        "transactions": [
            {
                "date": "2025-03-15",
                "amount": "-45.90",
                "currency": "EUR",
                "payee": payee,
                "reason": "Beitrag",
            }
        ]
    }


class Cli:
    def __init__(self, tmp_path: Path, *answers: Any) -> None:
        self.data_dir = tmp_path / "data"
        self.llm = FakeLLM(*answers)
        settings = Settings(data_dir=self.data_dir)
        self.app = create_app(
            app_factory=lambda: build_app(settings, llm=self.llm),
            exports_dir=lambda: self.data_dir / "exports",
        )

    def run(self, *args: str):  # type: ignore[no-untyped-def]
        return runner.invoke(self.app, list(args))


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return make_text_pdf(tmp_path / "avis.pdf", [RECEIPT_LINES])


def summary_rows(cli: Cli, tmp_path: Path) -> list[list[str]]:
    out = tmp_path / "summary.csv"
    assert cli.run("summarize", "-o", str(out)).exit_code == 0
    text = out.read_bytes().decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))


def test_ac03_10_import_pdf_through_the_cli(tmp_path: Path, pdf: Path) -> None:
    cli = Cli(tmp_path, answer())

    result = cli.run("import", str(pdf))

    assert result.exit_code == 0, result.output
    assert "avis.pdf: archived, 1 new, 0 duplicate" in result.output
    for secret in ("Muster Versicherung", "45,90", "DE89"):
        assert secret not in result.output
    rows = summary_rows(cli, tmp_path)
    assert rows[1][:4] == ["Muster Versicherung AG", "15.03.2025", "-45,90", "Beitrag"]
    assert rows[1][5] == "avis.pdf"
    assert len(list((cli.data_dir / "documents").rglob("*.pdf"))) == 1


def test_ac01_24_reimporting_a_pdf_does_not_call_the_llm_again(tmp_path: Path, pdf: Path) -> None:
    cli = Cli(tmp_path, answer("Muster Versicherung AG"), answer("Muster Versicherung AG GmbH"))
    cli.run("import", str(pdf))
    assert len(cli.llm.calls) == 1

    second = cli.run("import", str(pdf))

    assert second.exit_code == 0
    assert "already archived, 0 new, 1 duplicate" in second.output
    assert len(cli.llm.calls) == 1
    assert len(summary_rows(cli, tmp_path)) == 2  # header + one transaction


def test_ac03_2_scanned_pdf_fails_cleanly_and_is_not_archived(tmp_path: Path) -> None:
    cli = Cli(tmp_path)
    scan = make_textless_pdf(tmp_path / "scan.pdf")

    result = cli.run("import", str(scan))

    assert result.exit_code == 1
    assert "scanned" in result.output and "Traceback" not in result.output
    assert cli.llm.calls == []
    assert not (cli.data_dir / "documents").exists()


def test_ac03_6_unusable_model_output_fails_the_file_not_the_batch(
    tmp_path: Path, pdf: Path
) -> None:
    cli = Cli(tmp_path, {"transactions": []}, {"transactions": []})
    csv_file = Path(__file__).parent.parent / "fixtures" / "sparkasse_synthetic.csv"

    result = cli.run("import", str(pdf), str(csv_file))

    assert result.exit_code == 1
    assert "avis.pdf: could not read payment data" in result.output
    assert "sparkasse_synthetic.csv: archived, 5 new" in result.output
