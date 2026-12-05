"""List archived documents, newest first."""

from __future__ import annotations

from taxa.application.dto import ListDocumentsResult
from taxa.application.ports.driven import DocumentStore


class ListDocuments:
    def __init__(self, *, documents: DocumentStore) -> None:
        self._documents = documents

    def execute(self) -> ListDocumentsResult:
        return ListDocumentsResult(documents=self._documents.list_all())
