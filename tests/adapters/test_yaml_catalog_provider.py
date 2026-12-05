from __future__ import annotations

from pathlib import Path

import pytest

from taxa.adapters.driven.catalog.yaml_catalog import YamlCatalogProvider
from taxa.domain.catalog import Direction
from taxa.domain.errors import InvalidCatalog

SOURCE_LIST_IDS = {2, 3, 4, *range(13, 58)}
NEVER_PAYMENTS = {2, 3, 4, 25, 27, 28, 30, 32, 41, 42, 43, 44, 50, 54, 55, 56, 57}


def write(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "catalog.yaml"
    path.write_text(content, encoding="utf-8")
    return path


def test_ac05_5_shipped_catalog_contains_every_id_of_the_source_list() -> None:
    catalog = YamlCatalogProvider().load()

    ids = {c.id for c in catalog} - {0}
    assert ids == SOURCE_LIST_IDS


def test_ac05_5_headings_and_documents_are_not_payment_relevant() -> None:
    catalog = YamlCatalogProvider().load()
    assignable = {c.id for c in catalog.assignable()}

    assert assignable.isdisjoint(NEVER_PAYMENTS)
    assert {13, 17, 18, 23, 26, 31, 33, 36, 39, 45, 53} <= assignable
    assert 0 in assignable


def test_ac05_5_names_follow_the_source_list() -> None:
    catalog = YamlCatalogProvider().load()

    assert catalog.get(17).name == "Privathaftpflicht"
    assert catalog.get(13).name == "Krankenversicherung"
    assert catalog.get(39).name == "Steuerberater"
    assert catalog.get(18).direction is Direction.EXPENSE
    assert catalog.get(13).hint != ""


def test_ac05_6_loads_custom_file(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "categories:\n"
        "  - {id: 1, name: Eins, section: S, payment_relevant: true, direction: income, hint: h}\n",
    )

    catalog = YamlCatalogProvider(path).load()

    assert catalog.get(1).direction is Direction.INCOME
    assert [c.id for c in catalog.assignable()] == [0, 1]


def test_ac05_6_defaults_for_optional_fields(tmp_path: Path) -> None:
    catalog = YamlCatalogProvider(write(tmp_path, "categories:\n  - {id: 1, name: Eins}\n")).load()

    entry = catalog.get(1)
    assert (entry.payment_relevant, entry.direction, entry.hint, entry.section) == (
        False,
        Direction.EITHER,
        "",
        "",
    )


@pytest.mark.parametrize(
    "content",
    [
        "categories:\n  - {name: NoId}\n",
        "categories:\n  - {id: 1}\n",
        "categories:\n  - {id: 1, name: ''}\n",
        "categories:\n  - {id: x, name: A}\n",
        "categories:\n  - {id: 1, name: A, direction: sideways}\n",
        "categories:\n  - {id: 1, name: A, payment_relevant: maybe}\n",
        "categories:\n  - {id: 1, name: A}\n  - {id: 1, name: B}\n",
        "categories: nope\n",
        "just: text\n",
        "- a\n- b\n",
        ": : not yaml [\n",
    ],
)
def test_ac05_6_rejects_malformed_catalogs(tmp_path: Path, content: str) -> None:
    with pytest.raises(InvalidCatalog):
        YamlCatalogProvider(write(tmp_path, content)).load()


def test_ac05_6_missing_custom_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(InvalidCatalog):
        YamlCatalogProvider(tmp_path / "nope.yaml").load()
