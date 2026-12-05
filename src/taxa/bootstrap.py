"""Composition root: the only module that knows concrete adapter classes."""

from __future__ import annotations

from taxa.adapters.driven.catalog.yaml_catalog import YamlCatalogProvider
from taxa.adapters.driven.export.csv_review_sheet import CsvReviewSheet
from taxa.adapters.driven.export.csv_summary_exporter import CsvSummaryExporter
from taxa.adapters.driven.llm.lazy_llm import LazyLLM
from taxa.adapters.driven.llm.ollama_llm import OllamaLLM
from taxa.adapters.driven.parsing.csv_bank_parser import CsvBankParser
from taxa.adapters.driven.parsing.pdf_statement_parser import PdfStatementParser
from taxa.adapters.driven.storage.fs_document_store import FsDocumentStore
from taxa.adapters.driven.storage.json_repositories import (
    JsonCategorizationRepository,
    JsonTransactionRepository,
)
from taxa.adapters.driven.system_clock import SystemClock
from taxa.application.facade import TaxaApp
from taxa.application.ports.driven import LLM, Clock
from taxa.application.use_cases.build_summary import BuildSummary
from taxa.application.use_cases.categorize_transactions import CategorizeTransactions
from taxa.application.use_cases.export_review_sheet import ExportReviewSheet
from taxa.application.use_cases.export_summary import ExportSummary
from taxa.application.use_cases.import_review_sheet import ImportReviewSheet
from taxa.application.use_cases.import_statements import ImportStatements
from taxa.application.use_cases.list_catalog import ListCatalog
from taxa.application.use_cases.list_documents import ListDocuments
from taxa.application.use_cases.list_review_rows import ListReviewRows
from taxa.application.use_cases.review_categorization import ReviewCategorization
from taxa.config import Settings

USER_CATALOG_NAME = "catalog.yaml"


def build_app(settings: Settings, clock: Clock | None = None, llm: LLM | None = None) -> TaxaApp:
    """Wire adapters into use cases. `clock` and `llm` can be injected (tests, other providers)."""
    clock = clock or SystemClock()
    llm = llm or LazyLLM(
        lambda: OllamaLLM(
            base_url=settings.ollama_url,
            model=settings.text_model,
            allow_remote=settings.allow_remote_llm,
        )
    )
    user_catalog = settings.data_dir / USER_CATALOG_NAME
    catalog = YamlCatalogProvider(user_catalog if user_catalog.is_file() else None)

    documents = FsDocumentStore(root=settings.data_dir, clock=clock)
    transactions = JsonTransactionRepository(root=settings.data_dir)
    categorizations = JsonCategorizationRepository(root=settings.data_dir)
    sheet = CsvReviewSheet()

    build_summary = BuildSummary(transactions=transactions, documents=documents)
    review = ReviewCategorization(
        transactions=transactions, categorizations=categorizations, catalog=catalog
    )
    return TaxaApp(
        import_statements=ImportStatements(
            parsers=[CsvBankParser(), PdfStatementParser(llm)],
            documents=documents,
            transactions=transactions,
        ),
        list_documents=ListDocuments(documents=documents),
        build_summary=build_summary,
        export_summary=ExportSummary(build_summary=build_summary, exporter=CsvSummaryExporter()),
        list_catalog=ListCatalog(catalog=catalog),
        categorize_transactions=CategorizeTransactions(
            transactions=transactions, categorizations=categorizations, catalog=catalog, llm=llm
        ),
        review_categorization=review,
        list_review_rows=ListReviewRows(
            transactions=transactions, categorizations=categorizations, catalog=catalog
        ),
        export_review_sheet=ExportReviewSheet(
            transactions=transactions,
            categorizations=categorizations,
            catalog=catalog,
            sheet=sheet,
        ),
        import_review_sheet=ImportReviewSheet(sheet=sheet, review=review),
    )
