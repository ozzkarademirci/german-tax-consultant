"""Content-addressed archive of imported originals on the local filesystem."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from taxa.adapters.driven.private_fs import ensure_private_dir, write_private_atomic
from taxa.application.dto import ArchiveResult, StoredDocument
from taxa.application.ports.driven import Clock
from taxa.domain.errors import DocumentNotFound, StorageCorrupt

_UNSAFE = re.compile(r"[^\w.\- ]")
_MAX_NAME = 120


def _safe_name(name: str) -> str:
    return _UNSAFE.sub("_", name)[-_MAX_NAME:]


def _validate_entry(entry: dict[str, Any]) -> None:
    if not (
        isinstance(entry["name"], str)
        and isinstance(entry["path"], str)
        and isinstance(entry["size"], int)
    ):
        raise TypeError("bad manifest entry")
    datetime.fromisoformat(entry["imported_at"])


class FsDocumentStore:
    """Files at `<root>/documents/<year>/<sha256[:12]>-<name>`, index in `manifest.json`."""

    def __init__(self, *, root: Path, clock: Clock) -> None:
        self._root = root
        self._clock = clock
        self._manifest_path = root / "manifest.json"

    @staticmethod
    def _read(source: Path) -> bytes:
        try:
            return source.read_bytes()
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            raise DocumentNotFound(f"file not found or unreadable: {source.name}") from None

    def find_existing(self, source: Path) -> StoredDocument | None:
        return self.get(hashlib.sha256(self._read(source)).hexdigest())

    def add(self, source: Path) -> ArchiveResult:
        data = self._read(source)
        document_id = hashlib.sha256(data).hexdigest()
        manifest = self._load()
        existing = manifest.get(document_id)
        if existing is not None:
            return ArchiveResult(document=self._to_document(document_id, existing), is_new=False)

        imported_at = self._clock.now()
        relative = (
            Path("documents")
            / str(imported_at.year)
            / f"{document_id[:12]}-{_safe_name(source.name)}"
        )
        ensure_private_dir(self._root)
        write_private_atomic(self._root / relative, data)
        entry = {
            "name": source.name,
            "path": relative.as_posix(),
            "size": len(data),
            "imported_at": imported_at.isoformat(),
        }
        manifest[document_id] = entry
        self._save(manifest)
        return ArchiveResult(document=self._to_document(document_id, entry), is_new=True)

    def get(self, document_id: str) -> StoredDocument | None:
        entry = self._load().get(document_id)
        return None if entry is None else self._to_document(document_id, entry)

    def list_all(self) -> list[StoredDocument]:
        manifest = self._load()
        indexed = list(enumerate(manifest.items()))
        indexed.sort(key=lambda item: (item[1][1]["imported_at"], item[0]), reverse=True)
        return [self._to_document(doc_id, entry) for _, (doc_id, entry) in indexed]

    def _to_document(self, document_id: str, entry: dict[str, Any]) -> StoredDocument:
        return StoredDocument(
            id=document_id,
            name=entry["name"],
            path=self._root / entry["path"],
            size=entry["size"],
            imported_at=datetime.fromisoformat(entry["imported_at"]),
        )

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self._manifest_path.exists():
            return {}
        try:
            payload = json.loads(self._manifest_path.read_text(encoding="utf-8"))
            documents = payload["documents"]
            for entry in documents.values():
                entry["name"], entry["path"], entry["size"], entry["imported_at"]
                datetime.fromisoformat(entry["imported_at"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise StorageCorrupt(
                f"unreadable archive manifest: {self._manifest_path.name}"
            ) from exc
        return dict(documents)

    def _save(self, documents: dict[str, dict[str, Any]]) -> None:
        payload = json.dumps({"version": 1, "documents": documents}, ensure_ascii=False, indent=2)
        write_private_atomic(self._manifest_path, payload.encode("utf-8"))
