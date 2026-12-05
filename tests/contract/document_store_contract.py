"""Contract every DocumentStore implementation must satisfy (Liskov)."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from pathlib import Path

import pytest

from taxa.application.dto import StoredDocument
from taxa.application.ports.driven import DocumentStore
from taxa.domain.errors import DocumentNotFound


class DocumentStoreContract(ABC):
    @abstractmethod
    def make_store(self, tmp_path: Path) -> DocumentStore: ...

    @abstractmethod
    def read_stored(self, store: DocumentStore, document: StoredDocument) -> bytes: ...

    @staticmethod
    def write(tmp_path: Path, name: str, content: bytes) -> Path:
        path = tmp_path / "incoming" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_ac01_10_add_stores_content_addressed_copy(self, tmp_path: Path) -> None:
        store = self.make_store(tmp_path)
        source = self.write(tmp_path, "statement.csv", b"a;b\n1;2\n")

        result = store.add(source)

        assert result.is_new is True
        assert result.document.id == hashlib.sha256(b"a;b\n1;2\n").hexdigest()
        assert result.document.name == "statement.csv"
        assert result.document.size == 8
        assert self.read_stored(store, result.document) == b"a;b\n1;2\n"

    def test_ac01_11_identical_content_is_stored_once(self, tmp_path: Path) -> None:
        store = self.make_store(tmp_path)
        first = store.add(self.write(tmp_path, "one.csv", b"same"))
        second = store.add(self.write(tmp_path, "other-name.csv", b"same"))

        assert second.is_new is False
        assert second.document.id == first.document.id
        assert len(store.list_all()) == 1

    def test_ac01_12_get_returns_document_or_none(self, tmp_path: Path) -> None:
        store = self.make_store(tmp_path)
        added = store.add(self.write(tmp_path, "a.csv", b"x")).document

        assert store.get(added.id) == added
        assert store.get("0" * 64) is None

    def test_ac01_12_list_all_is_newest_first(self, tmp_path: Path) -> None:
        store = self.make_store(tmp_path)
        older = store.add(self.write(tmp_path, "old.csv", b"old")).document
        newer = store.add(self.write(tmp_path, "new.csv", b"new")).document

        assert [d.id for d in store.list_all()] == [newer.id, older.id]

    def test_ac01_23_find_existing_matches_by_content(self, tmp_path: Path) -> None:
        store = self.make_store(tmp_path)
        added = store.add(self.write(tmp_path, "a.csv", b"same-content")).document

        same_content_other_name = self.write(tmp_path, "b.csv", b"same-content")
        different = self.write(tmp_path, "c.csv", b"other-content")

        assert store.find_existing(same_content_other_name) == added
        assert store.find_existing(different) is None

    def test_ac01_23_find_existing_on_missing_file_raises(self, tmp_path: Path) -> None:
        store = self.make_store(tmp_path)

        with pytest.raises(DocumentNotFound):
            store.find_existing(tmp_path / "missing.csv")
