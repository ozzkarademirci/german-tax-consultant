"""Stage browser uploads as private temporary files for the import use case."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

ALLOWED_SUFFIXES = {".csv", ".pdf"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
_CHUNK = 1024 * 1024


@dataclass(frozen=True, slots=True)
class Staged:
    """An upload: `path` is set when it was written, `error` when it was rejected."""

    name: str
    path: Path | None = None
    error: str = ""


def safe_name(client_name: str | None) -> str:
    name = Path((client_name or "").replace("\\", "/")).name.strip()
    return name if name and not name.startswith(".") else "upload"


class UploadStager:
    def __init__(self, root: Path, limit: int = MAX_UPLOAD_BYTES) -> None:
        self._root = root
        self._limit = limit
        self._count = 0

    def stage(self, client_name: str | None, stream: BinaryIO) -> Staged:
        name = safe_name(client_name)
        if Path(name).suffix.lower() not in ALLOWED_SUFFIXES:
            return Staged(name, error="only .csv and .pdf files are supported")
        self._count += 1
        folder = self._root / str(self._count)  # one folder per file: equal names never clash
        folder.mkdir(mode=0o700)
        target = folder / name
        written = 0
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            while chunk := stream.read(_CHUNK):
                written += len(chunk)
                if written > self._limit:
                    return Staged(name, error=f"file is larger than {self._limit // 2**20} MB")
                out.write(chunk)
        return Staged(name, path=target)


@contextmanager
def staging_area(limit: int = MAX_UPLOAD_BYTES) -> Iterator[UploadStager]:
    root = Path(tempfile.mkdtemp(prefix="taxa-upload-"))  # mkdtemp creates it with mode 0700
    try:
        yield UploadStager(root, limit)
    finally:
        shutil.rmtree(root, ignore_errors=True)
