from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from taxa.application.dto import (
    ExportReviewRequest,
    ImportReviewRequest,
    ListReviewRowsRequest,
    ReviewRequest,
    ReviewSheetContents,
    RowEdit,
)
from taxa.application.use_cases.export_review_sheet import ExportReviewSheet
from taxa.application.use_cases.import_review_sheet import ImportReviewSheet
from taxa.application.use_cases.list_catalog import ListCatalog
from taxa.application.use_cases.list_review_rows import ListReviewRows
from taxa.application.use_cases.review_categorization import ReviewCategorization
from taxa.domain.catalog import Catalog, Category, Direction
from taxa.domain.categorization import Categorization, Source, Status
from taxa.domain.transaction import Transaction
from tests.fakes.memory import (
    InMemoryCategorizationRepository,
    InMemoryReviewSheet,
    InMemoryTransactionRepository,
    StaticCatalogProvider,
)


def category(id_: int, name: str, relevant: bool = True) -> Category:
    return Category(
        id=id_, name=name, section="S", payment_relevant=relevant, direction=Direction.EXPENSE
    )


CATALOG = Catalog(
    [
        category(13, "Krankenversicherung"),
        category(17, "Privathaftpflicht"),
        category(25, "Heading", False),
    ]
)


def tx(payee: str, day: int = 1, year: int = 2025) -> Transaction:
    return Transaction.create(
        booking_date=date(year, 1, day),
        amount=Decimal("-10.00"),
        payee=payee,
        reason="Grund",
        occurrence_index=0,
        currency="EUR",
        source_doc_id="d",
    )


def proposed(tx_id: str, category_id: int = 13, status: Status = Status.PROPOSED) -> Categorization:
    return Categorization(tx_id, category_id, "LLM Grund", 0.8, status, Source.LLM)


class Env:
    def __init__(self, *txs: Transaction) -> None:
        self.txs = list(txs) or [tx("A")]
        self.transactions = InMemoryTransactionRepository()
        self.transactions.add_many(self.txs)
        self.categorizations = InMemoryCategorizationRepository()
        self.catalog = StaticCatalogProvider(CATALOG)
        self.review = ReviewCategorization(
            transactions=self.transactions,
            categorizations=self.categorizations,
            catalog=self.catalog,
        )


# ----------------------------------------------------------- ReviewCategorization


def test_ac07_1_different_category_is_an_edit_by_the_user() -> None:
    env = Env()
    env.categorizations.save_many([proposed(env.txs[0].id, 13)])

    result = env.review.execute(ReviewRequest([RowEdit(env.txs[0].id, category_id=0)]))

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None
    assert (saved.category_id, saved.status, saved.source, saved.confidence) == (
        0,
        Status.EDITED,
        Source.USER,
        1.0,
    )
    assert "LLM Grund" not in saved.reason
    assert (result.updated, result.unchanged, list(result.errors)) == (1, 0, [])


def test_ac07_1_edit_without_prior_categorization_creates_one() -> None:
    env = Env()

    env.review.execute(ReviewRequest([RowEdit(env.txs[0].id, category_id=17)]))

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None
    assert (saved.category_id, saved.status, saved.source) == (17, Status.EDITED, Source.USER)


def test_ac07_1_editing_an_edited_row_again_changes_it() -> None:
    env = Env()
    env.categorizations.save_many([proposed(env.txs[0].id, 13).edit(17)])

    result = env.review.execute(ReviewRequest([RowEdit(env.txs[0].id, category_id=0)]))

    assert env.categorizations.get(env.txs[0].id).category_id == 0  # type: ignore[union-attr]
    assert result.updated == 1


def test_ac07_2_same_category_confirms() -> None:
    env = Env()
    env.categorizations.save_many([proposed(env.txs[0].id, 13)])

    result = env.review.execute(ReviewRequest([RowEdit(env.txs[0].id, category_id=13)]))

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None
    assert (saved.category_id, saved.status, saved.source) == (13, Status.CONFIRMED, Source.LLM)
    assert result.updated == 1


def test_ac07_2_confirm_flag_confirms_and_keeps_category() -> None:
    env = Env()
    env.categorizations.save_many([proposed(env.txs[0].id, 17, Status.NEEDS_REVIEW)])

    env.review.execute(ReviewRequest([RowEdit(env.txs[0].id, confirm=True)]))

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None and (saved.category_id, saved.status) == (17, Status.CONFIRMED)


def test_ac07_2_already_reviewed_rows_stay_unchanged() -> None:
    env = Env(tx("A"), tx("B", day=2))
    confirmed = proposed(env.txs[0].id, 13).confirm()
    edited = proposed(env.txs[1].id, 13).edit(17)
    env.categorizations.save_many([confirmed, edited])

    result = env.review.execute(
        ReviewRequest(
            [
                RowEdit(env.txs[0].id, confirm=True),
                RowEdit(env.txs[1].id, category_id=17),
                RowEdit(env.txs[1].id),
            ]
        )
    )

    assert (result.updated, result.unchanged) == (0, 3)
    assert env.categorizations.get(env.txs[0].id) == confirmed
    assert env.categorizations.get(env.txs[1].id) == edited


def test_ac07_2_confirm_without_categorization_is_an_error() -> None:
    env = Env()

    result = env.review.execute(ReviewRequest([RowEdit(env.txs[0].id, confirm=True)]))

    assert result.updated == 0
    assert len(result.errors) == 1 and "nothing to confirm" in result.errors[0]


def test_ac07_3_unknown_transaction_is_reported_and_others_applied() -> None:
    env = Env()

    result = env.review.execute(
        ReviewRequest([RowEdit("f" * 64, category_id=13), RowEdit(env.txs[0].id, category_id=17)])
    )

    assert result.updated == 1
    assert len(result.errors) == 1 and "unknown transaction" in result.errors[0]
    assert env.categorizations.get(env.txs[0].id).category_id == 17  # type: ignore[union-attr]


def test_ac07_4_unknown_or_non_assignable_category_is_reported() -> None:
    env = Env(tx("A"), tx("B", day=2), tx("C", day=3))

    result = env.review.execute(
        ReviewRequest(
            [
                RowEdit(env.txs[0].id, category_id=999),
                RowEdit(env.txs[1].id, category_id=25),  # heading, not assignable
                RowEdit(env.txs[2].id, category_id=13),
            ]
        )
    )

    assert result.updated == 1
    assert len(result.errors) == 2
    assert all("category" in e for e in result.errors)
    assert env.categorizations.get(env.txs[0].id) is None
    assert env.categorizations.get(env.txs[1].id) is None


def test_ac07_3_errors_do_not_leak_statement_content() -> None:
    env = Env(tx("Geheimer Empfänger"))

    result = env.review.execute(ReviewRequest([RowEdit("a" * 64, category_id=13)]))

    assert "Geheimer" not in " ".join(result.errors)


# ----------------------------------------------------------- ExportReviewSheet


def test_ac07_6_rows_combine_transaction_and_categorization(tmp_path: Path) -> None:
    late, early, plain = tx("Late", day=9), tx("Early", day=2), tx("Plain", day=5)
    env = Env(late, early, plain)
    env.categorizations.save_many(
        [
            proposed(early.id, 13),
            Categorization(late.id, 17, "weil", 0.6, Status.NEEDS_REVIEW, Source.LLM),
        ]
    )
    sheet = InMemoryReviewSheet()
    destination = tmp_path / "review.csv"

    result = ExportReviewSheet(
        transactions=env.transactions,
        categorizations=env.categorizations,
        catalog=env.catalog,
        sheet=sheet,
    ).execute(ExportReviewRequest(destination=destination))

    ((rows, written_to),) = sheet.written
    assert written_to == destination and result.rows_written == 3
    assert [r.payee for r in rows] == ["Early", "Plain", "Late"]
    early_row, plain_row, late_row = rows
    assert (early_row.category_id, early_row.category_name, early_row.llm_reason) == (
        13,
        "Krankenversicherung",
        "LLM Grund",
    )
    assert (early_row.confidence, early_row.status) == (0.8, "proposed")
    assert (late_row.category_id, late_row.category_name, late_row.status) == (
        17,
        "Privathaftpflicht",
        "needs_review",
    )
    assert (
        plain_row.category_id,
        plain_row.category_name,
        plain_row.llm_reason,
        plain_row.confidence,
    ) == (None, "", "", None)
    assert plain_row.status == "uncategorized"
    assert early_row.transaction_id == early.id and early_row.amount == Decimal("-10.00")


def test_ac07_6_year_filter_and_unknown_catalog_id(tmp_path: Path) -> None:
    old, new = tx("Old", year=2024), tx("New", year=2025)
    env = Env(old, new)
    env.categorizations.save_many([proposed(new.id, 4711)])
    sheet = InMemoryReviewSheet()

    ExportReviewSheet(
        transactions=env.transactions,
        categorizations=env.categorizations,
        catalog=env.catalog,
        sheet=sheet,
    ).execute(ExportReviewRequest(destination=tmp_path / "r.csv", year=2025))

    ((rows, _),) = sheet.written
    assert [r.payee for r in rows] == ["New"]
    assert rows[0].category_name == "(unbekannte Kategorie)"


# ----------------------------------------------------------- ImportReviewSheet


def test_ac07_11_applies_sheet_edits_and_merges_errors(tmp_path: Path) -> None:
    env = Env(tx("A"), tx("B", day=2))
    env.categorizations.save_many([proposed(env.txs[1].id, 13).confirm()])
    contents = ReviewSheetContents(
        edits=[
            RowEdit(env.txs[0].id, category_id=17),
            RowEdit(env.txs[1].id, confirm=True),
            RowEdit("0" * 64, category_id=13),
        ],
        errors=["line 7: user_category_id 'abc' is not a whole number"],
    )

    result = ImportReviewSheet(sheet=InMemoryReviewSheet(contents), review=env.review).execute(
        ImportReviewRequest(source=tmp_path / "x.csv")
    )

    assert (result.updated, result.unchanged) == (1, 1)
    assert len(result.errors) == 2
    assert result.errors[0].startswith("line 7")
    assert any("unknown transaction" in e for e in result.errors)


# ----------------------------------------------------------- ListCatalog


def test_ac09_13_list_catalog_returns_assignable_categories() -> None:
    result = ListCatalog(catalog=StaticCatalogProvider(CATALOG)).execute()

    assert [c.id for c in result.categories] == [0, 13, 17]


# ----------------------------------------------------------------- ListReviewRows


def list_rows(env: Env) -> ListReviewRows:
    return ListReviewRows(
        transactions=env.transactions, categorizations=env.categorizations, catalog=env.catalog
    )


def test_ac07_12_list_returns_the_rows_the_export_writes(tmp_path: Path) -> None:
    late, early, plain = tx("Late", day=9), tx("Early", day=2), tx("Plain", day=5)
    env = Env(late, early, plain)
    env.categorizations.save_many([proposed(early.id, 13), proposed(late.id, 4711)])
    sheet = InMemoryReviewSheet()
    ExportReviewSheet(
        transactions=env.transactions,
        categorizations=env.categorizations,
        catalog=env.catalog,
        sheet=sheet,
    ).execute(ExportReviewRequest(destination=tmp_path / "r.csv"))

    listed = list_rows(env).execute(ListReviewRowsRequest())

    ((written, _),) = sheet.written
    assert list(listed.rows) == written
    assert [r.status for r in listed.rows] == ["proposed", "uncategorized", "proposed"]


def test_ac07_12_list_filters_by_year() -> None:
    old, new = tx("Old", year=2024), tx("New", year=2025)
    env = Env(old, new)

    result = list_rows(env).execute(ListReviewRowsRequest(year=2025))

    assert [r.payee for r in result.rows] == ["New"]


def test_ac07_13_list_without_transactions_is_empty() -> None:
    env = Env()
    env.transactions = InMemoryTransactionRepository()

    result = ListReviewRows(
        transactions=env.transactions, categorizations=env.categorizations, catalog=env.catalog
    ).execute(ListReviewRowsRequest())

    assert list(result.rows) == []
