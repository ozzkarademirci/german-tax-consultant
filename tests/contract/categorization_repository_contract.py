"""Contract every CategorizationRepository implementation must satisfy (Liskov)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from taxa.application.ports.driven import CategorizationRepository
from taxa.domain.categorization import Categorization, Source, Status


def cat(
    tx_id: str,
    category_id: int = 13,
    status: Status = Status.PROPOSED,
    reason: str = "Grund äöü",
    confidence: float = 0.8,
) -> Categorization:
    return Categorization(
        transaction_id=tx_id,
        category_id=category_id,
        reason=reason,
        confidence=confidence,
        status=status,
        source=Source.LLM,
    )


class CategorizationRepositoryContract(ABC):
    @abstractmethod
    def make_repo(self, tmp_path: Path) -> CategorizationRepository: ...

    def test_ac06_18_get_returns_saved_item_or_none(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        item = cat("t1")
        repo.save_many([item])

        assert repo.get("t1") == item
        assert repo.get("missing") is None

    def test_ac06_18_save_many_upserts_by_transaction_id(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        repo.save_many([cat("t1", 13), cat("t2", 17)])

        repo.save_many([cat("t1", 0, Status.EDITED)])

        assert repo.get("t1") == cat("t1", 0, Status.EDITED)
        assert repo.get("t2") == cat("t2", 17)
        assert len(repo.find_all()) == 2

    def test_ac06_18_find_all_returns_everything(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        assert repo.find_all() == []

        repo.save_many([cat("a"), cat("b"), cat("c")])

        assert {c.transaction_id for c in repo.find_all()} == {"a", "b", "c"}

    def test_ac06_18_save_many_with_nothing_is_fine(self, tmp_path: Path) -> None:
        repo = self.make_repo(tmp_path)
        repo.save_many([])

        assert repo.find_all() == []
