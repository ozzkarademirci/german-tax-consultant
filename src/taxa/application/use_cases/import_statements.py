"""Import bank statements: parse, archive the original, persist transactions."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from taxa.application.dto import FileOutcome, ImportRequest, ImportResult
from taxa.application.ports.driven import DocumentStore, StatementParser, TransactionRepository
from taxa.domain.errors import TaxaError, UnsupportedFormat
from taxa.domain.transaction import transactions_from_raw

logger = logging.getLogger(__name__)


class ImportStatements:
    def __init__(
        self,
        *,
        parsers: Sequence[StatementParser],
        documents: DocumentStore,
        transactions: TransactionRepository,
    ) -> None:
        self._parsers = tuple(parsers)
        self._documents = documents
        self._transactions = transactions

    def execute(self, request: ImportRequest) -> ImportResult:
        logger.info("import started: %d file(s)", len(request.paths))
        result = ImportResult(outcomes=[self._import_one(path) for path in request.paths])
        logger.info(
            "import finished: %d new, %d duplicate, %d failed",
            result.new_transactions,
            result.duplicate_transactions,
            result.failed,
        )
        return result

    def _import_one(self, path: Path) -> FileOutcome:
        try:
            known = self._already_imported(path)
            if known is not None:
                return known
            parser = self._select_parser(path)
            raw = parser.parse(path)  # parse first: unparseable files are never archived
            archived = self._documents.add(path)
        except TaxaError as exc:
            logger.warning("import failed (%s file): %s", path.suffix.lower(), type(exc).__name__)
            return FileOutcome(path=path, error=str(exc))

        transactions = transactions_from_raw(raw, source_doc_id=archived.document.id)
        new = self._transactions.add_many(transactions)
        logger.debug(
            "imported %s file as document %s: %d new, %d duplicate",
            path.suffix.lower(),
            archived.document.id[:12],
            new,
            len(transactions) - new,
        )
        return FileOutcome(
            path=path,
            document_id=archived.document.id,
            is_new_document=archived.is_new,
            new_transactions=new,
            duplicate_transactions=len(transactions) - new,
        )

    def _already_imported(self, path: Path) -> FileOutcome | None:
        """Skip parsing for archived files that have transactions: LLM-based parsers may
        word the same document differently, which would otherwise create duplicates."""
        existing = self._documents.find_existing(path)
        if existing is None:
            return None
        stored = sum(1 for tx in self._transactions.find() if tx.source_doc_id == existing.id)
        if stored == 0:
            return None
        logger.debug("document %s is already archived: skipped parsing", existing.id[:12])
        return FileOutcome(
            path=path,
            document_id=existing.id,
            is_new_document=False,
            new_transactions=0,
            duplicate_transactions=stored,
        )

    def _select_parser(self, path: Path) -> StatementParser:
        for parser in self._parsers:
            if parser.supports(path):
                return parser
        raise UnsupportedFormat(f"no parser supports {path.name}")
