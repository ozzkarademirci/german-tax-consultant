from __future__ import annotations

import ast
import logging
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from taxa.application.dto import ListReviewRowsRequest, ReviewRequest, RowEdit
from taxa.bootstrap import build_app
from taxa.domain.errors import LLMUnavailable
from tests.e2e.test_cli_categorize import Cli, read_sheet
from tests.e2e.test_web import FIXTURE, Web
from tests.fakes.memory import FakeLLM

SRC = Path(__file__).resolve().parents[2] / "src" / "taxa"
STATEMENT_CONTENT = (
    "Muster Versicherung",
    "Haftpflicht",
    "Apotheke",
    "Rezept",
    "Gehalt",
    "Beispiel GmbH",
    "12,90",
    "2.500,00",
    "23,45",
    "DE0000",
    "sparkasse_synthetic",
)


def messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == level]


# ------------------------------------------------------------------------ AC-00.10


def test_ac00_10_loggers_use_module_names_and_only_logging_config_configures() -> None:
    offenders: list[str] = []
    loggers = 0
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            name = node.func.attr
            if name == "getLogger" and path.name != "logging_config.py":
                loggers += 1
                if not (len(node.args) == 1 and ast.unparse(node.args[0]) == "__name__"):
                    offenders.append(f"{path.name}: {ast.unparse(node)}")
            if (
                name in {"basicConfig", "addHandler", "setLevel"}
                and path.name != "logging_config.py"
            ):
                offenders.append(f"{path.name}: {name}")
    assert loggers >= 5
    assert offenders == []


def test_ac00_10_log_calls_use_lazy_arguments() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"debug", "info", "warning", "error", "exception"}
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in {"logger", "log"}
                and node.args
                and isinstance(node.args[0], ast.JoinedStr)
            ):
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


# ------------------------------------------------------------------------ AC-00.13


def test_ac00_13_cli_flow_logs_key_events_at_info(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cli = Cli(tmp_path)
    with caplog.at_level(logging.DEBUG, logger="taxa"):
        assert cli.run("import", str(FIXTURE)).exit_code == 0
        assert cli.run("categorize", "--year", "2025").exit_code == 0
        sheet = cli.data_dir / "exports" / "categorized-2025.csv"
        row = next(r for r in read_sheet(sheet) if r["category_id"])
        row["user_category_id"] = "17"
        assert cli.run("review-export", "--year", "2025").exit_code == 0

    info = messages(caplog, logging.INFO)
    assert "import started: 1 file(s)" in info
    assert "import finished: 5 new, 0 duplicate, 0 failed" in info
    assert "categorize started: 4 to classify, 0 skipped" in info
    assert any(m.startswith("categorize finished: 4 categorized") for m in info)
    debug = messages(caplog, logging.DEBUG)
    assert any(re.fullmatch(r"batch classified: 4/4", m) for m in debug)
    assert any(m.startswith("imported .csv file as document ") for m in debug)


def test_ac00_13_review_is_logged_with_counts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cli = Cli(tmp_path).imported()
    app = build_app(cli.settings, llm=cli.llm)
    first = app.list_review_rows.execute(ListReviewRowsRequest()).rows[0].transaction_id

    with caplog.at_level(logging.INFO, logger="taxa"):
        app.review_categorization.execute(
            ReviewRequest([RowEdit(first, category_id=17), RowEdit("nope", category_id=0)])
        )

    assert messages(caplog, logging.INFO) == ["review applied: 1 updated, 0 unchanged, 1 error(s)"]
    assert first not in caplog.text


def test_ac00_13_failures_are_logged_at_warning_or_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cli = Cli(tmp_path, llm=FakeLLM(LLMUnavailable("Ollama is not running")))
    cli.imported()
    with caplog.at_level(logging.DEBUG, logger="taxa"):
        assert cli.run("categorize").exit_code == 1
        assert cli.run("import", str(tmp_path / "missing.csv")).exit_code == 1

    assert messages(caplog, logging.ERROR) == ["categorize aborted after 0 of 5: LLMUnavailable"]
    warnings = messages(caplog, logging.WARNING)
    assert len(warnings) == 1 and warnings[0].startswith("import failed (.csv file): ")


# ------------------------------------------------------------------------ AC-00.11


def test_ac00_11_cli_logs_never_contain_statement_content(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cli = Cli(tmp_path)
    with caplog.at_level(logging.DEBUG, logger="taxa"):
        cli.run("import", str(FIXTURE))
        cli.run("import", str(FIXTURE))
        cli.run("categorize")
        cli.run("review-export")
        cli.run("summarize")
    sheet = cli.data_dir / "exports" / "categorized-all.csv"
    transaction_ids = [r["id"].removeprefix("tx-") for r in read_sheet(sheet)]

    assert caplog.records
    for secret in (*STATEMENT_CONTENT, *transaction_ids):
        assert secret not in caplog.text
    assert "Traceback" not in caplog.text


def test_ac00_11_web_logs_never_contain_statement_content(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    web = Web(tmp_path)
    with caplog.at_level(logging.DEBUG, logger="taxa"):
        web.upload(("sparkasse_synthetic.csv", FIXTURE.read_bytes()))
        web.client.post("/categorize", data={"year": "2025"})
        ids = [p.split('"')[0] for p in web.client.get("/review").text.split('id="row-')[1:]]
        web.client.post(f"/review/{ids[0]}", data={"category_id": "17"})
        web.client.get("/summary?year=2025")
        web.client.get("/summary.csv?year=2025")

    assert caplog.records
    for secret in (*STATEMENT_CONTENT, *ids, "year=2025"):
        assert secret not in caplog.text


# ------------------------------------------------------------------------ AC-11.14


def test_ac11_14_requests_are_logged_with_route_templates(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    web = Web(tmp_path).imported()
    first = next(p.split('"')[0] for p in web.client.get("/review").text.split('id="row-')[1:])

    with caplog.at_level(logging.INFO, logger="taxa"):
        web.client.get("/summary?year=2025")
        web.client.post(f"/review/{first}", data={"category_id": "0"})
        web.client.get("/does-not-exist")

    lines = [m for m in messages(caplog, logging.INFO) if "->" in m]
    pattern = r"(GET|POST) (\S+) -> (\d{3}) \(\d+ ms\)"
    parsed = [re.fullmatch(pattern, m) for m in lines]
    assert all(parsed), lines
    assert [(m[1], m[2], m[3]) for m in parsed if m] == [
        ("GET", "/summary", "200"),
        ("POST", "/review/{transaction_id}", "200"),
        ("GET", "(unmatched)", "404"),
    ]


def test_ac11_14_busy_refusals_are_logged_at_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    held: list[Callable[[], None]] = []
    web = Web(tmp_path, spawn=held.append).imported()
    web.client.post("/categorize")

    with caplog.at_level(logging.INFO, logger="taxa"):
        assert web.client.post("/categorize").status_code == 409

    assert "write refused: another change is in progress" in messages(caplog, logging.WARNING)
