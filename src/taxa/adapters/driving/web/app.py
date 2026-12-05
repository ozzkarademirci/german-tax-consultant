"""Web adapter (FastAPI + HTMX). Thin: form -> request DTO -> use case -> rendered HTML."""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask

from taxa.adapters.driving.web.jobs import CategorizeJob, Spawner, WriteGate, spawn_thread
from taxa.adapters.driving.web.uploads import MAX_UPLOAD_BYTES, staging_area
from taxa.application.dto import (
    CategorizeRequest,
    ExportSummaryRequest,
    ImportRequest,
    ListReviewRowsRequest,
    ReviewRequest,
    ReviewRow,
    RowEdit,
    SummaryRequest,
)
from taxa.application.facade import TaxaApp
from taxa.domain.catalog import Category
from taxa.domain.errors import TaxaError

HERE = Path(__file__).parent
BUSY = "Another change is in progress (for example categorization). Try again in a moment."
log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ImportLine:
    name: str
    ok: bool
    message: str


@dataclass(frozen=True, slots=True)
class ReviewData:
    rows: Sequence[ReviewRow]
    categories: Sequence[Category]
    year: int | None


def format_amount(value: Decimal) -> str:
    text = f"{value:,.2f}"
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def format_date(value: date) -> str:
    return value.strftime("%d.%m.%Y")


def parse_year(raw: str | None) -> int | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        raise HTTPException(status_code=422, detail="Year must be a number.") from None


def create_web_app(
    *,
    app_factory: Callable[[], TaxaApp],
    spawn: Spawner = spawn_thread,
    max_upload_bytes: int = MAX_UPLOAD_BYTES,
) -> FastAPI:
    app = FastAPI(title="taxa", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.filters["amount"] = format_amount
    templates.env.filters["day"] = format_date
    cache: list[TaxaApp] = []
    gate = WriteGate()
    job = CategorizeJob(gate, spawn)

    def container() -> TaxaApp:
        if not cache:
            cache.append(app_factory())
        return cache[0]

    def render(
        request: Request, name: str, status_code: int = 200, **context: object
    ) -> HTMLResponse:
        return templates.TemplateResponse(request, name, context, status_code=status_code)

    def busy(request: Request) -> HTMLResponse:
        log.warning("write refused: another change is in progress")
        return render(request, "message.html", 409, message=BUSY, ok=False)

    @app.middleware("http")
    async def no_leaks(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as error:
            log.error("request failed: %s", type(error).__name__)
            response = render(request, "message.html", 500, message="Unexpected error.", ok=False)
        route = getattr(request.scope.get("route"), "path", "(unmatched)")  # template, no ids
        log.info(
            "%s %s -> %d (%d ms)",
            request.method,
            route,
            response.status_code,
            round((time.perf_counter() - started) * 1000),
        )
        return response

    @app.exception_handler(TaxaError)
    async def taxa_error(request: Request, error: TaxaError) -> HTMLResponse:
        return render(request, "message.html", 400, message=str(error), ok=False)

    # ------------------------------------------------------------------ import

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        documents = container().list_documents.execute().documents
        return render(request, "index.html", documents=documents, page="import")

    @app.get("/documents", response_class=HTMLResponse)
    def documents(request: Request) -> HTMLResponse:
        documents = container().list_documents.execute().documents
        return render(request, "documents.html", documents=documents)

    @app.post("/import", response_class=HTMLResponse)
    def import_files(request: Request, files: Annotated[list[UploadFile], File()]) -> HTMLResponse:
        if not gate.try_acquire():
            return busy(request)
        try:
            with staging_area(max_upload_bytes) as stager:
                staged = [stager.stage(upload.filename, upload.file) for upload in files]
                paths = [item.path for item in staged if item.path is not None]
                outcomes = {}
                if paths:
                    result = container().import_statements.execute(ImportRequest(paths=paths))
                    outcomes = {outcome.path: outcome for outcome in result.outcomes}
                lines = []
                for item in staged:
                    outcome = outcomes.get(item.path) if item.path else None
                    if outcome is None:
                        lines.append(ImportLine(item.name, False, item.error or "not imported"))
                    elif outcome.ok:
                        state = "archived" if outcome.is_new_document else "already archived"
                        lines.append(
                            ImportLine(
                                item.name,
                                True,
                                f"{state}, {outcome.new_transactions} new, "
                                f"{outcome.duplicate_transactions} duplicate",
                            )
                        )
                    else:
                        lines.append(ImportLine(item.name, False, outcome.error or "failed"))
        finally:
            gate.release()
        response = render(request, "import_result.html", lines=lines)
        response.headers["HX-Trigger"] = "taxa-documents"
        return response

    # ---------------------------------------------------------------- categorize

    @app.post("/categorize", response_class=HTMLResponse)
    def categorize(
        request: Request,
        year: Annotated[str, Form()] = "",
        recategorize: Annotated[str, Form()] = "",
    ) -> HTMLResponse:
        wanted = parse_year(year)
        again = recategorize == "1"

        def run(progress: Callable[[int, int], None]):  # type: ignore[no-untyped-def]
            return container().categorize_transactions.execute(
                CategorizeRequest(year=wanted, recategorize=again, on_progress=progress)
            )

        if not job.start(run):
            return busy(request)
        return categorize_panel(request)

    @app.get("/categorize/status", response_class=HTMLResponse)
    def categorize_status(request: Request) -> HTMLResponse:
        response = categorize_panel(request)
        if job.status.state in {"finished", "failed"}:
            response.headers["HX-Trigger"] = "taxa-refresh"
        return response

    def categorize_panel(request: Request) -> HTMLResponse:
        return render(request, "categorize_status.html", status=job.status)

    # -------------------------------------------------------------------- review

    def review_data(year: int | None) -> ReviewData:
        wired = container()
        rows = wired.list_review_rows.execute(ListReviewRowsRequest(year=year)).rows
        categories = wired.list_catalog.execute().categories
        return ReviewData(rows=rows, categories=categories, year=year)

    @app.get("/review", response_class=HTMLResponse)
    def review(request: Request, year: str = "") -> HTMLResponse:
        data = review_data(parse_year(year))
        return render(
            request,
            "review.html",
            page="review",
            status=job.status,
            rows=data.rows,
            categories=data.categories,
            year=data.year,
        )

    @app.get("/review/table", response_class=HTMLResponse)
    def review_table(request: Request, year: str = "") -> HTMLResponse:
        data = review_data(parse_year(year))
        return render(request, "review_table.html", rows=data.rows, categories=data.categories)

    @app.post("/review/{transaction_id}", response_class=HTMLResponse)
    def review_row(
        request: Request,
        transaction_id: str,
        category_id: Annotated[str, Form()] = "",
        confirm: Annotated[str, Form()] = "",
    ) -> HTMLResponse:
        edit = _edit_from_form(transaction_id, category_id, confirm)
        if not gate.try_acquire():
            return busy(request)
        error = ""
        try:
            if edit is None:
                error = "Choose a category."
            else:
                result = container().review_categorization.execute(ReviewRequest(edits=[edit]))
                error = "; ".join(result.errors)
        finally:
            gate.release()
        data = review_data(None)
        row = next((r for r in data.rows if r.transaction_id == transaction_id), None)
        if row is None:
            return render(request, "message.html", 404, message="Unknown payment.", ok=False)
        return render(request, "review_row.html", row=row, categories=data.categories, error=error)

    # ------------------------------------------------------------------- summary

    @app.get("/summary", response_class=HTMLResponse)
    def summary(request: Request, year: str = "") -> HTMLResponse:
        wanted = parse_year(year)
        rows = container().build_summary.execute(SummaryRequest(year=wanted)).rows
        return render(request, "summary.html", page="summary", rows=rows, year=wanted)

    @app.get("/summary.csv")
    def summary_csv(year: str = "") -> FileResponse:
        wanted = parse_year(year)
        folder = Path(tempfile.mkdtemp(prefix="taxa-export-"))
        name = f"summary-{wanted if wanted else 'all'}.csv"
        try:
            container().export_summary.execute(
                ExportSummaryRequest(destination=folder / name, year=wanted)
            )
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return FileResponse(
            folder / name,
            media_type="text/csv",
            filename=name,
            background=BackgroundTask(shutil.rmtree, folder, ignore_errors=True),
        )

    return app


def _edit_from_form(transaction_id: str, category_id: str, confirm: str) -> RowEdit | None:
    if confirm == "1":
        return RowEdit(transaction_id=transaction_id, confirm=True)
    text = category_id.strip()
    if not text:
        return None
    try:
        return RowEdit(transaction_id=transaction_id, category_id=int(text))
    except ValueError:
        return None
