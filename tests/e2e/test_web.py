from __future__ import annotations

import csv
import io
import logging
import stat
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taxa.adapters.driving.web import uploads
from taxa.adapters.driving.web.app import create_web_app
from taxa.adapters.driving.web.jobs import CategorizeJob, WriteGate
from taxa.application.dto import CategorizeResult
from taxa.bootstrap import build_app
from taxa.config import Settings
from taxa.domain.errors import LLMUnavailable
from tests.fakes.memory import FakeLLM

FIXTURE = Path(__file__).parent.parent / "fixtures" / "sparkasse_synthetic.csv"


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


def run_now(work: Callable[[], None]) -> None:
    work()


class Web:
    def __init__(
        self, tmp_path: Path, llm: Any = None, spawn: Any = run_now, limit: int | None = None
    ) -> None:
        self.data_dir = tmp_path / "data"
        settings = Settings(data_dir=self.data_dir)
        fake = llm if llm is not None else FakeLLM(*([classify] * 20))
        options: dict[str, Any] = {} if limit is None else {"max_upload_bytes": limit}
        self.app = create_web_app(
            app_factory=lambda: build_app(settings, llm=fake), spawn=spawn, **options
        )
        self.client = TestClient(self.app)

    def upload(self, *files: tuple[str, bytes]) -> Any:
        return self.client.post("/import", files=[("files", (n, io.BytesIO(b))) for n, b in files])

    def imported(self) -> Web:
        assert self.upload(("s.csv", FIXTURE.read_bytes())).status_code == 200
        return self


@pytest.fixture
def web(tmp_path: Path) -> Web:
    return Web(tmp_path)


def tx_ids(web: Web) -> list[str]:
    html = web.client.get("/review").text
    return [part.split('"')[0] for part in html.split('id="row-')[1:]]


# ------------------------------------------------------------------------- AC-11.1


def test_ac11_1_index_shows_hint_for_empty_archive_and_disclaimer(web: Web) -> None:
    page = web.client.get("/")

    assert page.status_code == 200
    assert "No documents yet" in page.text
    assert "not tax advice" in page.text.lower()


def test_ac11_1_index_lists_documents_newest_first(web: Web) -> None:
    web.imported()
    web.upload(("second.csv", FIXTURE.read_bytes().replace(b"Beitrag", b"Extra")))

    page = web.client.get("/documents").text

    assert page.index("second.csv") < page.index("s.csv")


# ------------------------------------------------------------------------- AC-11.2


def test_ac11_2_import_reports_counts_per_file(web: Web) -> None:
    response = web.upload(("s.csv", FIXTURE.read_bytes()))

    assert response.status_code == 200
    assert "s.csv: archived, 5 new, 0 duplicate" in response.text
    assert response.headers["HX-Trigger"] == "taxa-documents"
    again = web.upload(("s.csv", FIXTURE.read_bytes()))
    assert "already archived, 0 new, 5 duplicate" in again.text


def test_ac11_2_failing_or_unsupported_file_does_not_stop_the_others(web: Web) -> None:
    response = web.upload(
        ("notes.txt", b"hello"),
        ("broken.csv", b"\x00\x01 not a statement"),
        ("good.csv", FIXTURE.read_bytes()),
    )

    text = response.text
    assert "notes.txt: only .csv and .pdf files are supported" in text
    assert "FAILED - broken.csv" in text
    assert "OK - good.csv" in text


# ------------------------------------------------------------------------- AC-11.3


def test_ac11_3_uploads_are_private_and_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[Path, int, int]] = []
    original = uploads.UploadStager.stage

    def spy(self: uploads.UploadStager, name: str | None, stream: Any) -> uploads.Staged:
        staged = original(self, name, stream)
        if staged.path is not None:
            seen.append(
                (
                    staged.path,
                    stat.S_IMODE(staged.path.stat().st_mode),
                    stat.S_IMODE(staged.path.parent.parent.stat().st_mode),
                )
            )
        return staged

    monkeypatch.setattr(uploads.UploadStager, "stage", spy)
    web = Web(tmp_path)

    web.upload(("../../evil/s.csv", FIXTURE.read_bytes()))

    ((path, file_mode, root_mode),) = seen
    assert (file_mode, root_mode) == (0o600, 0o700)
    assert path.name == "s.csv" and ".." not in path.parts[-3:]
    assert not path.exists() and not path.parent.parent.exists()


def test_ac11_3_staging_area_is_removed_when_the_import_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roots: list[Path] = []
    original = uploads.tempfile.mkdtemp

    def spy(*args: Any, **kwargs: Any) -> str:
        made = original(*args, **kwargs)
        roots.append(Path(made))
        return made

    monkeypatch.setattr(uploads.tempfile, "mkdtemp", spy)
    web = Web(tmp_path, llm=FakeLLM())
    web.client = TestClient(web.app, raise_server_exceptions=False)

    monkeypatch.setattr(
        "taxa.application.use_cases.import_statements.ImportStatements.execute",
        lambda self, request: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    response = web.upload(("s.csv", FIXTURE.read_bytes()))

    assert response.status_code == 500
    assert roots and not any(root.exists() for root in roots)


# ------------------------------------------------------------------------- AC-11.4


def test_ac11_4_oversized_upload_is_rejected(tmp_path: Path) -> None:
    web = Web(tmp_path, limit=100)

    response = web.upload(("big.csv", b"x" * 101), ("ok.csv", b"x" * 10))

    assert "big.csv: file is larger than" in response.text
    assert web.client.get("/documents").text.count("big.csv") == 0


# ------------------------------------------------------------------------- AC-11.5


def test_ac11_5_categorize_job_reports_progress_and_result(web: Web) -> None:
    web.imported()

    started = web.client.post("/categorize", data={"year": "2025"})
    status = web.client.get("/categorize/status")

    assert started.status_code == 200
    assert "Done: " in status.text and "categorized" in status.text
    assert status.headers["HX-Trigger"] == "taxa-refresh"
    rows = web.client.get("/review/table").text
    assert "proposed" in rows or "needs_review" in rows


def test_ac11_5_status_is_idle_before_any_job(web: Web) -> None:
    assert web.client.get("/categorize/status").text.strip().startswith("<div")
    assert "HX-Trigger" not in web.client.get("/categorize/status").headers


def test_ac11_5_running_job_shows_progress_and_keeps_polling(tmp_path: Path) -> None:
    held: list[Callable[[], None]] = []
    web = Web(tmp_path, spawn=held.append).imported()

    web.client.post("/categorize")
    running = web.client.get("/categorize/status")

    assert 'hx-trigger="every 1s"' in running.text and "Classifying" in running.text
    held[0]()
    assert 'hx-trigger="every 1s"' not in web.client.get("/categorize/status").text


def test_ac11_5_llm_failure_is_shown_without_traceback(tmp_path: Path) -> None:
    web = Web(tmp_path, llm=FakeLLM(LLMUnavailable("Ollama is not running"))).imported()

    web.client.post("/categorize")
    status = web.client.get("/categorize/status")

    assert "Categorization failed: Ollama is not running" in status.text
    assert "Traceback" not in status.text


def test_ac11_5_unexpected_job_error_hides_details() -> None:
    job = CategorizeJob(WriteGate(), spawn=run_now)

    def boom(_: Callable[[int, int], None]) -> CategorizeResult:
        raise RuntimeError("payee Secret GmbH")

    job.start(boom)

    assert job.status.state == "failed" and "Secret" not in job.status.error


def test_ac11_5_invalid_year_is_a_422(web: Web) -> None:
    assert web.client.get("/review?year=abc").status_code == 422


# ------------------------------------------------------------------------- AC-11.6


def test_ac11_6_writes_are_refused_while_categorizing(tmp_path: Path) -> None:
    held: list[Callable[[], None]] = []
    web = Web(tmp_path, spawn=held.append).imported()
    ids = tx_ids(web)
    web.client.post("/categorize")

    second = web.client.post("/categorize")
    imported = web.upload(("again.csv", FIXTURE.read_bytes()))
    edited = web.client.post(f"/review/{ids[0]}", data={"category_id": "0"})

    for response in (second, imported, edited):
        assert response.status_code == 409 and "in progress" in response.text
    held[0]()
    assert web.client.post(f"/review/{ids[0]}", data={"category_id": "0"}).status_code == 200


def test_ac11_6_gate_serializes_concurrent_starts() -> None:
    gate = WriteGate()
    release = threading.Event()
    job = CategorizeJob(gate, spawn=lambda work: threading.Thread(target=work).start())

    def slow(_: Callable[[int, int], None]) -> CategorizeResult:
        release.wait(5)
        return CategorizeResult(0, 0, 0)

    assert job.start(slow) is True
    assert job.start(slow) is False
    release.set()


# ------------------------------------------------------------------------- AC-11.7


def test_ac11_7_review_lists_rows_with_category_selector(web: Web) -> None:
    web.imported()

    page = web.client.get("/review")

    assert page.status_code == 200
    assert page.text.count("<select") == 5
    assert "Muster Versicherung AG" in page.text and "uncategorized" in page.text
    assert "Nicht steuerrelevant" in page.text
    assert "-12,90" in page.text and "03.01.2025" in page.text


def test_ac11_7_year_filter_and_empty_hint(web: Web) -> None:
    assert "No payments yet" in web.client.get("/review").text
    web.imported()

    only_2024 = web.client.get("/review?year=2024")

    assert only_2024.text.count("<select") == 1


# ------------------------------------------------------------------------- AC-11.8


def test_ac11_8_choosing_a_category_edits_the_row(web: Web) -> None:
    web.imported()
    web.client.post("/categorize")
    first, haftpflicht = tx_ids(web)[:2]  # proposed: "Nicht steuerrelevant" and 17

    response = web.client.post(f"/review/{first}", data={"category_id": "17"})
    same = web.client.post(f"/review/{haftpflicht}", data={"category_id": "17"})

    assert response.status_code == 200 and f'id="row-{first}"' in response.text
    assert "pill edited" in response.text
    assert "pill confirmed" in same.text


def test_ac11_8_confirm_keeps_the_current_category(web: Web) -> None:
    web.imported()
    web.client.post("/categorize")
    first = tx_ids(web)[0]

    response = web.client.post(f"/review/{first}", data={"confirm": "1", "category_id": "99999"})

    assert "pill confirmed" in response.text


def test_ac11_8_errors_are_shown_in_the_row(web: Web) -> None:
    web.imported()
    first = tx_ids(web)[0]

    unknown_category = web.client.post(f"/review/{first}", data={"category_id": "4711"})
    nothing_chosen = web.client.post(f"/review/{first}", data={})
    unknown_row = web.client.post("/review/does-not-exist", data={"category_id": "0"})

    assert unknown_category.status_code == 200 and 'class="bad"' in unknown_category.text
    assert "Choose a category." in nothing_chosen.text
    assert unknown_row.status_code == 404


# ------------------------------------------------------------------------- AC-11.9


def test_ac11_9_summary_lists_payments(web: Web) -> None:
    web.imported()

    page = web.client.get("/summary?year=2025")

    assert "Beispiel Apotheke" in page.text and "Rezept Nr 4711" in page.text
    assert "Beitrag Dezember" not in page.text
    assert "/summary.csv?year=2025" in page.text


def test_ac11_9_csv_download_matches_the_export_use_case(tmp_path: Path) -> None:
    web = Web(tmp_path).imported()
    expected = tmp_path / "expected.csv"
    from taxa.application.dto import ExportSummaryRequest

    build_app(Settings(data_dir=web.data_dir), llm=FakeLLM()).export_summary.execute(
        ExportSummaryRequest(destination=expected, year=2025)
    )

    response = web.client.get("/summary.csv?year=2025")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="summary-2025.csv"' in response.headers["content-disposition"]
    assert response.content == expected.read_bytes()
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
    assert len(rows) == 5  # header + 4 payments in 2025


# ------------------------------------------------------------------------ AC-11.10


def test_ac11_10_statement_text_is_html_escaped(web: Web) -> None:
    evil = (
        '"Buchungstag";"Buchungstext";"Verwendungszweck";"Beguenstigter/Zahlungspflichtiger";'
        '"Betrag";"Waehrung"\n"03.01.25";"X";"<img src=x onerror=alert(1)>";'
        '"<script>alert(1)</script>";"-1,00";"EUR"\n'
    )

    web.upload(("<b>x</b>.csv", evil.encode()))

    for url in ("/review", "/summary", "/documents"):
        page = web.client.get(url).text
        assert "<script>alert" not in page and "<img src=x" not in page and "<b>x</b>" not in page
    assert "&lt;script&gt;" in web.client.get("/summary").text


# ------------------------------------------------------------------------ AC-11.11


def test_ac11_11_domain_errors_render_their_message_only(tmp_path: Path) -> None:
    web = Web(tmp_path)
    web.client = TestClient(web.app, raise_server_exceptions=False)

    def fail(self: Any) -> Any:
        raise LLMUnavailable("no model")

    import taxa.application.use_cases.list_catalog as module

    original = module.ListCatalog.execute
    module.ListCatalog.execute = fail  # type: ignore[method-assign]
    try:
        response = web.client.get("/review")
    finally:
        module.ListCatalog.execute = original  # type: ignore[method-assign]

    assert response.status_code == 400 and "no model" in response.text
    assert "Traceback" not in response.text


def test_ac11_11_unexpected_errors_are_generic_and_logged_without_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    web = Web(tmp_path).imported()
    web.client = TestClient(web.app, raise_server_exceptions=False)

    def boom(self: Any, request: Any) -> Any:
        raise RuntimeError("Muster Versicherung AG 12,90")

    monkeypatch.setattr("taxa.application.use_cases.build_summary.BuildSummary.execute", boom)
    with caplog.at_level(logging.DEBUG):
        response = web.client.get("/summary")

    assert response.status_code == 500 and "Unexpected error." in response.text
    assert "Muster" not in response.text
    assert "Muster" not in caplog.text and "Traceback" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_ac11_11_server_runs_without_access_log(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    import taxa.main as entry

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kw: calls.append(kw))
    monkeypatch.setattr(sys, "argv", ["taxa", "serve"])

    with pytest.raises(SystemExit):
        entry.main()

    ((options,),) = [(c,) for c in calls]
    assert options["access_log"] is False and options["host"] == "127.0.0.1"
