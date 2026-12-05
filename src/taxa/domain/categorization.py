"""A transaction's assignment to a catalog entry, with provenance."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum


class Status(StrEnum):
    PROPOSED = "proposed"
    NEEDS_REVIEW = "needs_review"
    CONFIRMED = "confirmed"
    EDITED = "edited"


class Source(StrEnum):
    LLM = "llm"
    RULE = "rule"
    USER = "user"


_LOCKED = frozenset({Status.CONFIRMED, Status.EDITED})


@dataclass(frozen=True, slots=True)
class Categorization:
    transaction_id: str
    category_id: int
    reason: str
    confidence: float
    status: Status
    source: Source

    def __post_init__(self) -> None:
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence must be within 0..1, got {self.confidence}")

    @property
    def is_locked(self) -> bool:
        """Locked rows are never overwritten by automatic categorization."""
        return self.status in _LOCKED

    def edit(self, category_id: int) -> Categorization:
        return replace(
            self,
            category_id=category_id,
            status=Status.EDITED,
            source=Source.USER,
            confidence=1.0,
        )

    def confirm(self) -> Categorization:
        return replace(self, status=Status.CONFIRMED)
