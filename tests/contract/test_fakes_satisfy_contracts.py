from __future__ import annotations

from pathlib import Path

from taxa.application.dto import StoredDocument
from taxa.application.ports.driven import (
    CategorizationRepository,
    DocumentStore,
    TransactionRepository,
)
from tests.contract.categorization_repository_contract import CategorizationRepositoryContract
from tests.contract.document_store_contract import DocumentStoreContract
from tests.contract.transaction_repository_contract import TransactionRepositoryContract
from tests.fakes.memory import (
    InMemoryCategorizationRepository,
    InMemoryDocumentStore,
    InMemoryTransactionRepository,
)


class TestInMemoryDocumentStore(DocumentStoreContract):
    def make_store(self, tmp_path: Path) -> DocumentStore:
        return InMemoryDocumentStore()

    def read_stored(self, store: DocumentStore, document: StoredDocument) -> bytes:
        assert isinstance(store, InMemoryDocumentStore)
        return store.contents[document.id]


class TestInMemoryTransactionRepository(TransactionRepositoryContract):
    def make_repo(self, tmp_path: Path) -> TransactionRepository:
        return InMemoryTransactionRepository()


class TestInMemoryCategorizationRepository(CategorizationRepositoryContract):
    def make_repo(self, tmp_path: Path) -> CategorizationRepository:
        return InMemoryCategorizationRepository()
