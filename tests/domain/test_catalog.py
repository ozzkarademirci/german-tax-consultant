import pytest

from taxa.domain.catalog import NOT_TAX_RELEVANT_ID, Catalog, Category, Direction
from taxa.domain.errors import InvalidCatalog, UnknownCategory


def cat(id_: int, name: str = "x", *, relevant: bool = True) -> Category:
    return Category(
        id=id_,
        name=name,
        section="S",
        payment_relevant=relevant,
        direction=Direction.EXPENSE,
        hint="",
    )


def test_ac05_1_always_contains_not_tax_relevant() -> None:
    catalog = Catalog([cat(13, "Krankenversicherung")])
    entry = catalog.get(NOT_TAX_RELEVANT_ID)
    assert entry.name == "Nicht steuerrelevant"
    assert entry.payment_relevant is True


def test_ac05_1_explicit_zero_entry_is_kept() -> None:
    custom = cat(0, "Nicht relevant (custom)")
    catalog = Catalog([custom, cat(13)])
    assert catalog.get(0).name == "Nicht relevant (custom)"


def test_ac05_2_rejects_duplicate_ids() -> None:
    with pytest.raises(InvalidCatalog):
        Catalog([cat(13), cat(13, "again")])


def test_ac05_3_assignable_is_zero_then_relevant_sorted() -> None:
    catalog = Catalog(
        [
            cat(39, "Steuerberater"),
            cat(27, "Kinder", relevant=False),
            cat(13, "Krankenversicherung"),
        ]
    )
    assert [c.id for c in catalog.assignable()] == [0, 13, 39]


def test_ac05_4_unknown_id_raises() -> None:
    with pytest.raises(UnknownCategory):
        Catalog([cat(13)]).get(999)


def test_ac05_4_contains() -> None:
    catalog = Catalog([cat(13)])
    assert 13 in catalog
    assert 999 not in catalog
