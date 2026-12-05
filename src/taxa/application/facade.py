"""The bundle of use cases a driving adapter (CLI, web, desktop) can call."""

from __future__ import annotations

from dataclasses import dataclass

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


@dataclass(frozen=True, slots=True)
class TaxaApp:
    import_statements: ImportStatements
    list_documents: ListDocuments
    build_summary: BuildSummary
    export_summary: ExportSummary
    list_catalog: ListCatalog
    categorize_transactions: CategorizeTransactions
    review_categorization: ReviewCategorization
    list_review_rows: ListReviewRows
    export_review_sheet: ExportReviewSheet
    import_review_sheet: ImportReviewSheet
