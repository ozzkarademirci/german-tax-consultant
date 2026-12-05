"""The tax-return catalog: which positions a payment can be assigned to."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum

from taxa.domain.errors import InvalidCatalog, UnknownCategory

NOT_TAX_RELEVANT_ID = 0


class Direction(StrEnum):
    EXPENSE = "expense"
    INCOME = "income"
    EITHER = "either"


@dataclass(frozen=True, slots=True)
class Category:
    id: int
    name: str
    section: str
    payment_relevant: bool
    direction: Direction
    hint: str = ""


_NOT_TAX_RELEVANT = Category(
    id=NOT_TAX_RELEVANT_ID,
    name="Nicht steuerrelevant",
    section="-",
    payment_relevant=True,
    direction=Direction.EITHER,
    hint="",
)


class Catalog:
    """Immutable lookup over catalog entries; id 0 is always present."""

    def __init__(self, categories: Iterable[Category]) -> None:
        by_id: dict[int, Category] = {}
        for category in categories:
            if category.id in by_id:
                raise InvalidCatalog(f"duplicate category id {category.id}")
            by_id[category.id] = category
        by_id.setdefault(NOT_TAX_RELEVANT_ID, _NOT_TAX_RELEVANT)
        self._by_id = by_id

    def get(self, category_id: int) -> Category:
        try:
            return self._by_id[category_id]
        except KeyError:
            raise UnknownCategory(f"unknown category id {category_id}") from None

    def __contains__(self, category_id: object) -> bool:
        return category_id in self._by_id

    def __iter__(self) -> Iterator[Category]:
        return iter(sorted(self._by_id.values(), key=lambda c: c.id))

    def assignable(self) -> list[Category]:
        """Id 0 first, then all payment-relevant entries ordered by id."""
        return [c for c in self if c.id == NOT_TAX_RELEVANT_ID or c.payment_relevant]
