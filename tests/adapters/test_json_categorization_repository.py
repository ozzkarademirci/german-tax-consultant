from __future__ import annotations

import stat
from pathlib import Path

import pytest

from taxa.adapters.driven.storage.json_repositories import JsonCategorizationRepository
from taxa.application.ports.driven import CategorizationRepository
from taxa.domain.categorization import Status
from taxa.domain.errors import StorageCorrupt
from tests.contract.categorization_repository_contract import CategorizationRepositoryContract, cat


class TestJsonCategorizationRepositoryContract(CategorizationRepositoryContract):
    def make_repo(self, tmp_path: Path) -> CategorizationRepository:
        return JsonCategorizationRepository(root=tmp_path / "data")


def test_ac06_19_persists_across_instances(tmp_path: Path) -> None:
    root = tmp_path / "data"
    original = cat("t1", 17, Status.EDITED, reason="Begründung mit Ümlaut", confidence=1.0)
    JsonCategorizationRepository(root=root).save_many([original])

    assert JsonCategorizationRepository(root=root).get("t1") == original


def test_ac06_19_file_is_private(tmp_path: Path) -> None:
    root = tmp_path / "data"
    JsonCategorizationRepository(root=root).save_many([cat("t1")])

    assert stat.S_IMODE((root / "categorizations.json").stat().st_mode) == 0o600
    assert stat.S_IMODE(root.stat().st_mode) == 0o700


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[1]",
        '[{"transaction_id": "x"}]',
        '[{"transaction_id":"x","category_id":1,'
        '"reason":"r","confidence":5,"status":"proposed","source":"llm"}]',
        '[{"transaction_id":"x","category_id":1,"reason":"r","confidence":0.5,'
        '"status":"nonsense","source":"llm"}]',
    ],
)
def test_ac06_19_corrupt_file_raises(tmp_path: Path, content: str) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "categorizations.json").write_text(content, encoding="utf-8")

    with pytest.raises(StorageCorrupt):
        JsonCategorizationRepository(root=root).find_all()
