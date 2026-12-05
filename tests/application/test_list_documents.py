from __future__ import annotations

from pathlib import Path

from taxa.application.use_cases.list_documents import ListDocuments
from tests.fakes.memory import InMemoryDocumentStore


def test_ac01_9_lists_documents_newest_first(tmp_path: Path) -> None:
    store = InMemoryDocumentStore()
    for name, content in (("old.csv", b"1"), ("new.csv", b"2")):
        path = tmp_path / name
        path.write_bytes(content)
        store.add(path)

    result = ListDocuments(documents=store).execute()

    assert [d.name for d in result.documents] == ["new.csv", "old.csv"]


def test_ac01_9_empty_archive_lists_nothing() -> None:
    assert list(ListDocuments(documents=InMemoryDocumentStore()).execute().documents) == []
