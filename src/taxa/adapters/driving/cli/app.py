"""Terminal adapter. Thin: arguments -> request DTO -> use case -> printed result."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from taxa.application.dto import (
    CategorizeRequest,
    ExportReviewRequest,
    ExportSummaryRequest,
    ImportRequest,
    ImportReviewRequest,
)
from taxa.application.facade import TaxaApp
from taxa.domain.errors import TaxaError


def _fail(error: TaxaError) -> NoReturn:
    typer.echo(f"Error: {error}", err=True)
    raise typer.Exit(1)


DISCLAIMER = "Organizational aid only - not tax advice. Verify with a Steuerberater or ELSTER."


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
LAN_WARNING = (
    "WARNING: the web page has no login. Anyone who can reach this address can read your "
    "payments and change categories. Use it only on a trusted home network."
)


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def create_app(
    app_factory: Callable[[], TaxaApp],
    exports_dir: Callable[[], Path],
    serve: Callable[[str, int], None] | None = None,
) -> typer.Typer:
    app = typer.Typer(
        help=f"taxa: turn bank statements into a payment list for your tax return.\n\n{DISCLAIMER}",
        no_args_is_help=True,
        add_completion=False,
    )
    cache: list[TaxaApp] = []

    def container() -> TaxaApp:
        """Build lazily so `--help` never touches the filesystem."""
        if not cache:
            cache.append(app_factory())
        return cache[0]

    @app.command("import")
    def import_statements(
        files: Annotated[
            list[Path],
            typer.Argument(help="Bank statement CSVs or text PDFs (PDFs use the local LLM)."),
        ],
    ) -> None:
        """Parse statements, archive the originals and store their transactions."""
        result = container().import_statements.execute(ImportRequest(paths=files))
        for outcome in result.outcomes:
            if outcome.ok:
                state = "archived" if outcome.is_new_document else "already archived"
                typer.echo(
                    f"OK    {outcome.path.name}: {state}, {outcome.new_transactions} new, "
                    f"{outcome.duplicate_transactions} duplicate"
                )
            else:
                typer.echo(f"FAIL  {outcome.path.name}: {outcome.error}")
        typer.echo(
            f"Total: {result.new_transactions} new, {result.duplicate_transactions} duplicate, "
            f"{result.failed} file(s) failed."
        )
        if result.failed:
            raise typer.Exit(1)

    @app.command("docs")
    def list_documents() -> None:
        """List archived statements, newest first."""
        documents = container().list_documents.execute().documents
        if not documents:
            typer.echo("No documents yet. Import one with: taxa import <file>")
            return
        for doc in documents:
            typer.echo(
                f"{doc.id[:12]}  {doc.imported_at:%Y-%m-%d %H:%M}  {doc.size:>9} B  {doc.name}"
            )

    @app.command("summarize")
    def summarize(
        year: Annotated[
            int | None, typer.Option(help="Only transactions booked in this year.")
        ] = None,
        output: Annotated[
            Path | None, typer.Option("-o", "--output", help="Target CSV file.")
        ] = None,
    ) -> None:
        """Write the payment list (payee; date; amount; reason) as CSV."""
        destination = output or exports_dir() / f"summary-{year if year else 'all'}.csv"
        result = container().export_summary.execute(
            ExportSummaryRequest(destination=destination, year=year)
        )
        typer.echo(f"Wrote {result.rows_written} row(s) to {result.destination}")

    @app.command("catalog")
    def show_catalog() -> None:
        """List the categories a payment can be assigned to."""
        try:
            categories = container().list_catalog.execute().categories
        except TaxaError as error:
            _fail(error)
        for category in categories:
            typer.echo(f"{category.id:>3}  {category.direction.value:<7}  {category.name}")

    @app.command("categorize")
    def categorize(
        year: Annotated[
            int | None, typer.Option(help="Only transactions booked in this year.")
        ] = None,
        output: Annotated[
            Path | None, typer.Option("-o", "--output", help="Review sheet (CSV).")
        ] = None,
        all_proposed: Annotated[
            bool, typer.Option("--all", help="Also re-classify rows that are only 'proposed'.")
        ] = False,
    ) -> None:
        """Let the local LLM propose a category per payment, then write the review sheet.

        Rows you confirmed or edited are never changed.
        """
        wired = container()
        destination = output or exports_dir() / f"categorized-{year if year else 'all'}.csv"
        try:
            result = wired.categorize_transactions.execute(
                CategorizeRequest(
                    year=year,
                    recategorize=all_proposed,
                    on_progress=lambda done, total: typer.echo(f"  classified {done}/{total}"),
                )
            )
            typer.echo(
                f"Categorized {result.categorized} "
                f"({result.needs_review} need review, {result.skipped} skipped)"
            )
            exported = wired.export_review_sheet.execute(
                ExportReviewRequest(destination=destination, year=year)
            )
        except TaxaError as error:
            _fail(error)
        typer.echo(f"Review sheet with {exported.rows_written} row(s): {exported.destination}")
        typer.echo(
            "Next: put the right category id into 'user_category_id' where needed "
            "(ids: taxa catalog), then run: taxa review-import <sheet>"
        )

    @app.command("review-export")
    def review_export(
        year: Annotated[
            int | None, typer.Option(help="Only transactions booked in this year.")
        ] = None,
        output: Annotated[
            Path | None, typer.Option("-o", "--output", help="Review sheet (CSV).")
        ] = None,
    ) -> None:
        """Write the review sheet with the current categorizations (no LLM call)."""
        destination = output or exports_dir() / f"categorized-{year if year else 'all'}.csv"
        try:
            exported = container().export_review_sheet.execute(
                ExportReviewRequest(destination=destination, year=year)
            )
        except TaxaError as error:
            _fail(error)
        typer.echo(f"Review sheet with {exported.rows_written} row(s): {exported.destination}")

    @app.command("review-import")
    def review_import(
        sheet: Annotated[Path, typer.Argument(help="The edited review sheet (CSV).")],
    ) -> None:
        """Apply your corrections from the review sheet; they survive later runs."""
        try:
            result = container().import_review_sheet.execute(ImportReviewRequest(source=sheet))
        except TaxaError as error:
            _fail(error)
        typer.echo(f"Review: {result.updated} updated, {result.unchanged} unchanged")
        for message in result.errors:
            typer.echo(f"  problem: {message}")
        if result.errors:
            raise typer.Exit(1)

    if serve is not None:

        @app.command("serve")
        def serve_web(
            host: Annotated[
                str,
                typer.Option(help="Address to bind. Use 0.0.0.0 to reach it from your home wifi."),
            ] = DEFAULT_HOST,
            port: Annotated[int, typer.Option(help="Port to listen on.")] = DEFAULT_PORT,
        ) -> None:
            """Start the web page (no login; trusted home network only)."""
            if not is_loopback(host):
                typer.echo(LAN_WARNING, err=True)
            typer.echo(f"Serving on http://{host}:{port} (Ctrl+C to stop)")
            serve(host, port)

    return app
