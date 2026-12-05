from __future__ import annotations

import stat
from datetime import datetime
from pathlib import Path

import pytest

from taxa.adapters.driven.storage.fs_document_store import FsDocumentStore
from taxa.application.dto import StoredDocument
from taxa.application.ports.driven import DocumentStore
from taxa.domain.errors import DocumentNotFound
from tests.contract.document_store_contract import DocumentStoreContract
from tests.fakes.memory import TickingClock


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def write(tmp_path: Path, name: str, content: bytes = b"data") -> Path:
    path = tmp_path / "incoming" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


class TestFsDocumentStoreContract(DocumentStoreContract):
    def make_store(self, tmp_path: Path) -> DocumentStore:
        return FsDocumentStore(root=tmp_path / "data", clock=TickingClock())

    def read_stored(self, store: DocumentStore, document: StoredDocument) -> bytes:
        return document.path.read_bytes()


def test_ac01_16_private_permissions(tmp_path: Path) -> None:
    root = tmp_path / "data"
    store = FsDocumentStore(root=root, clock=TickingClock())

    document = store.add(write(tmp_path, "s.csv")).document

    assert mode(root) == 0o700
    assert mode(document.path) == 0o600
    assert mode(root / "manifest.json") == 0o600
    assert mode(document.path.parent) == 0o700


def test_ac01_17_path_layout_uses_import_year_and_hash_prefix(tmp_path: Path) -> None:
    clock = TickingClock(datetime(2026, 3, 4, 10, 0, 0))
    store = FsDocumentStore(root=tmp_path / "data", clock=clock)

    document = store.add(write(tmp_path, "Konto 2025.csv")).document

    relative = document.path.relative_to(tmp_path / "data")
    assert relative.parts[:2] == ("documents", "2026")
    assert relative.name == f"{document.id[:12]}-Konto 2025.csv"


def test_ac01_17_unsafe_names_are_sanitized(tmp_path: Path) -> None:
    root = tmp_path / "data"
    store = FsDocumentStore(root=root, clock=TickingClock())
    source = write(tmp_path, "evil..name;rm -rf.csv")

    document = store.add(source).document

    assert document.path.parent == root / "documents" / "2026"
    assert "/" not in document.path.name
    assert document.name == "evil..name;rm -rf.csv"  # original name is kept as metadata
    assert document.path.exists()


def test_ac01_18_archive_persists_across_instances(tmp_path: Path) -> None:
    root = tmp_path / "data"
    first = FsDocumentStore(root=root, clock=TickingClock())
    added = first.add(write(tmp_path, "s.csv", b"persist")).document

    second = FsDocumentStore(root=root, clock=TickingClock())

    assert second.get(added.id) == added
    assert [d.id for d in second.list_all()] == [added.id]
    assert second.add(write(tmp_path, "again.csv", b"persist")).is_new is False


def test_ac01_19_missing_source_raises(tmp_path: Path) -> None:
    store = FsDocumentStore(root=tmp_path / "data", clock=TickingClock())

    with pytest.raises(DocumentNotFound):
        store.add(tmp_path / "nope.csv")
