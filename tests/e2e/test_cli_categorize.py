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
from taxa.domain.errors import LLMUnavailable
from tests.fakes.memory import FakeLLM

FIXTURE = Path(__file__).parent.parent / "fixtures" / "sparkasse_synthetic.csv"
runner = CliRunner()


def classify(_: int, prompt: str) -> dict[str, Any]:
    results = []
    for line in prompt.splitlines():
        if not (line.startswith("T") and line[1:2].isdigit() and " | " in line):
            continue
        number, _date, _amount, payee, reason = line.split(" | ")
        category = 17 if "Haftpflicht" in reason else 26 if "Apotheke" in payee else 0
        results.append(
            {"ref": number, "category_id": category, "confidence": 0.9, "reason": "Test"}
        )
    return {"results": results}


class Cli:
    def __init__(self, tmp_path: Path, llm: Any = None, **settings: Any) -> None:
        self.data_dir = tmp_path / "data"
        self.llm = llm if llm is not None else FakeLLM(*([classify] * 20))
        self.settings = Settings(data_dir=self.data_dir, **settings)
        use_fake = llm is not False
        self.app = create_app(
            app_factory=lambda: build_app(self.settings, llm=self.llm if use_fake else None),
            exports_dir=lambda: self.data_dir / "exports",
        )

    def run(self, *args: str):  # type: ignore[no-untyped-def]
        return runner.invoke(self.app, list(args))

    def imported(self) -> Cli:
        assert self.run("import", str(FIXTURE)).exit_code == 0
        return self


@pytest.fixture
def cli(tmp_path: Path) -> Cli:
    return Cli(tmp_path).imported()


def read_sheet(path: Path) -> list[dict[str, str]]:
    text = path.read_bytes().decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text, newline=""), delimiter=";"))


def write_sheet(path: Path, rows: list[dict[str, str]]) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), delimiter=";", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8-sig")


def by_payee(rows: list[dict[str, str]], payee: str) -> dict[str, str]:
    return next(r for r in rows if r["payee"] == payee)


def test_ac09_9_categorize_prints_counts_and_writes_the_sheet(cli: Cli, tmp_path: Path) -> None:
    out = tmp_path / "sheet.csv"

    result = cli.run("categorize", "-o", str(out))

    assert result.exit_code == 0, result.output
    assert "Categorized 5 (0 need review, 0 skipped)" in result.output
    rows = read_sheet(out)
    assert len(rows) == 5
    assert by_payee(rows, "Beispiel Apotheke")["category_id"] == "26"
    assert by_payee(rows, "Beispiel Apotheke")["status"] == "proposed"
    assert by_payee(rows, "Beispiel GmbH")["category_id"] == "0"
    assert {r["category_id"] for r in rows if "Haftpflicht" in r["reason"]} == {"17"}
    assert all(r["id"].startswith("tx-") and r["user_category_id"] == "" for r in rows)


def test_ac09_9_output_never_contains_statement_content(cli: Cli) -> None:
    result = cli.run("categorize")

    for secret in ("Muster Versicherung", "Haftpflicht", "Apotheke", "Gehalt", "DE0000"):
        assert secret not in result.output


def test_ac09_9_default_sheet_location_and_year(cli: Cli) -> None:
    cli.run("categorize")
    cli.run("categorize", "--year", "2025")

    assert len(read_sheet(cli.data_dir / "exports" / "categorized-all.csv")) == 5
    assert len(read_sheet(cli.data_dir / "exports" / "categorized-2025.csv")) == 4


def test_ac09_9_second_run_only_classifies_new_work_and_all_flag_redoes_proposed(cli: Cli) -> None:
    cli.run("categorize")
    calls_after_first = len(cli.llm.calls)

    second = cli.run("categorize")
    assert "Categorized 0 (0 need review, 5 skipped)" in second.output
    assert len(cli.llm.calls) == calls_after_first

    third = cli.run("categorize", "--all")
    assert "Categorized 5" in third.output
    assert len(cli.llm.calls) > calls_after_first


def test_ac09_10_unavailable_llm_is_a_clean_error(tmp_path: Path) -> None:
    cli = Cli(
        tmp_path, llm=FakeLLM(LLMUnavailable("cannot reach Ollama; start it with: ollama serve"))
    ).imported()

    result = cli.run("categorize")

    assert result.exit_code == 1
    assert "ollama serve" in result.output
    assert "Traceback" not in result.output
    assert isinstance(result.exception, SystemExit)


def test_ac00_5_remote_llm_url_is_refused_by_default(tmp_path: Path) -> None:
    cli = Cli(tmp_path, llm=False, ollama_url="http://llm.example.com:11434").imported()

    result = cli.run("categorize")

    assert result.exit_code == 1
    assert "non-local" in result.output
    assert "Traceback" not in result.output
    assert cli.run("docs").exit_code == 0  # commands that need no LLM are unaffected


def test_ac09_11_review_export_does_not_call_the_llm(tmp_path: Path) -> None:
    cli = Cli(tmp_path, llm=FakeLLM()).imported()
    out = tmp_path / "review.csv"

    result = cli.run("review-export", "-o", str(out))

    assert result.exit_code == 0, result.output
    assert cli.llm.calls == []
    rows = read_sheet(out)
    assert len(rows) == 5 and {r["status"] for r in rows} == {"uncategorized"}


def test_ac09_12_review_import_applies_edits_and_prints_counts(cli: Cli, tmp_path: Path) -> None:
    sheet = tmp_path / "sheet.csv"
    cli.run("categorize", "-o", str(sheet))
    rows = read_sheet(sheet)
    by_payee(rows, "Beispiel Apotheke")["user_category_id"] = "0"
    by_payee(rows, "Beispiel GmbH")["user_category_id"] = "0"  # same as proposed -> confirm
    write_sheet(sheet, rows)

    result = cli.run("review-import", str(sheet))

    assert result.exit_code == 0, result.output
    assert "2 updated, 0 unchanged" in result.output
    cli.run("review-export", "-o", str(sheet))
    after = read_sheet(sheet)
    assert (
        by_payee(after, "Beispiel Apotheke")["category_id"],
        by_payee(after, "Beispiel Apotheke")["status"],
    ) == ("0", "edited")
    assert by_payee(after, "Beispiel GmbH")["status"] == "confirmed"


def test_ac09_12_review_import_reports_errors_with_exit_code_1(cli: Cli, tmp_path: Path) -> None:
    sheet = tmp_path / "sheet.csv"
    cli.run("categorize", "-o", str(sheet))
    rows = read_sheet(sheet)
    rows[0]["user_category_id"] = "abc"
    rows[1]["user_category_id"] = "999"
    rows[2]["user_category_id"] = "17"
    write_sheet(sheet, rows)

    result = cli.run("review-import", str(sheet))

    assert result.exit_code == 1
    assert "1 updated" in result.output
    assert "whole number" in result.output and "999" in result.output


def test_ac09_12_review_import_of_missing_file_is_a_clean_error(cli: Cli, tmp_path: Path) -> None:
    result = cli.run("review-import", str(tmp_path / "gone.csv"))

    assert result.exit_code == 1
    assert "Traceback" not in result.output


def test_ac07_5_reviewed_rows_survive_later_categorize_runs(cli: Cli, tmp_path: Path) -> None:
    sheet = tmp_path / "sheet.csv"
    cli.run("categorize", "-o", str(sheet))
    rows = read_sheet(sheet)
    by_payee(rows, "Beispiel Apotheke")["user_category_id"] = "0"
    write_sheet(sheet, rows)
    cli.run("review-import", str(sheet))
    cli.llm.calls.clear()

    result = cli.run("categorize", "--all", "-o", str(sheet))

    assert "Categorized 4" in result.output and "1 skipped" in result.output
    assert all("Apotheke" not in call["prompt"] for call in cli.llm.calls)
    final = by_payee(read_sheet(sheet), "Beispiel Apotheke")
    assert (final["category_id"], final["status"]) == ("0", "edited")


def test_ac09_13_catalog_lists_assignable_categories(tmp_path: Path) -> None:
    cli = Cli(tmp_path)

    result = cli.run("catalog")

    assert result.exit_code == 0
    assert "Nicht steuerrelevant" in result.output
    assert "Krankenversicherung" in result.output and "Privathaftpflicht" in result.output
    assert "Unterschrift" not in result.output
    assert "Lohnsteuerbescheinigung" not in result.output


def test_ac05_7_catalog_in_data_dir_overrides_the_shipped_one(tmp_path: Path) -> None:
    cli = Cli(tmp_path)
    cli.data_dir.mkdir()
    (cli.data_dir / "catalog.yaml").write_text(
        "categories:\n"
        "  - {id: 1, name: Eigene Kategorie, payment_relevant: true, direction: expense}\n",
        encoding="utf-8",
    )

    result = cli.run("catalog")

    assert "Eigene Kategorie" in result.output
    assert "Krankenversicherung" not in result.output


def test_ac05_7_broken_user_catalog_is_a_clean_error(tmp_path: Path) -> None:
    cli = Cli(tmp_path)
    cli.data_dir.mkdir()
    (cli.data_dir / "catalog.yaml").write_text("categories: nope\n", encoding="utf-8")

    result = cli.run("catalog")

    assert result.exit_code == 1
    assert "Traceback" not in result.output
