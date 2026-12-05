"""Executable architecture rules (see specs/08-architecture.md)."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import re
import subprocess
import sys
from pathlib import Path
from typing import Protocol

import taxa.application.ports.driven as driven_ports
import taxa.application.use_cases as use_cases_pkg
from taxa.application.dto import ImportRequest
from taxa.application.use_cases.import_statements import ImportStatements
from taxa.domain.transaction import RawTransaction
from tests.fakes import memory

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "taxa"


def test_ac08_1_and_ac08_2_import_linter_contracts_hold() -> None:
    executable = Path(sys.executable).parent / "lint-imports"
    result = subprocess.run(
        [str(executable)], cwd=ROOT, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_ac08_3_every_use_case_exposes_only_execute() -> None:
    checked = 0
    for module_info in pkgutil.iter_modules(use_cases_pkg.__path__):
        module = importlib.import_module(f"{use_cases_pkg.__name__}.{module_info.name}")
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__:
                continue
            public = {
                name
                for name, member in inspect.getmembers(cls, inspect.isfunction)
                if not name.startswith("_")
            }
            assert public == {"execute"}, f"{cls.__name__} exposes {public}"
            checked += 1
    assert checked >= 4


FAKES = {
    "Clock": memory.TickingClock,
    "DocumentStore": memory.InMemoryDocumentStore,
    "StatementParser": memory.FakeParser,
    "TransactionRepository": memory.InMemoryTransactionRepository,
    "SummaryExporter": memory.RecordingSummaryExporter,
    "LLM": memory.FakeLLM,
    "CatalogProvider": memory.StaticCatalogProvider,
    "CategorizationRepository": memory.InMemoryCategorizationRepository,
    "ReviewSheet": memory.InMemoryReviewSheet,
}
STATEFUL_PORT_CONTRACTS = {
    "DocumentStore": "document_store_contract.py",
    "TransactionRepository": "transaction_repository_contract.py",
    "CategorizationRepository": "categorization_repository_contract.py",
}


def _ports() -> dict[str, type]:
    return {
        name: cls
        for name, cls in inspect.getmembers(driven_ports, inspect.isclass)
        if Protocol in cls.__mro__
        and cls is not Protocol
        and cls.__module__ == driven_ports.__name__
    }


def test_ac08_4_every_port_has_a_complete_fake() -> None:
    ports = _ports()
    assert set(ports) == set(FAKES), "register a fake for every new port in FAKES"
    for name, port in ports.items():
        required = {
            m for m, _ in inspect.getmembers(port, inspect.isfunction) if not m.startswith("_")
        }
        provided = {m for m, _ in inspect.getmembers(FAKES[name], inspect.isfunction)}
        assert required <= provided, f"fake for {name} lacks {required - provided}"


def test_ac08_4_stateful_ports_have_contract_suites() -> None:
    for port, filename in STATEFUL_PORT_CONTRACTS.items():
        assert port in _ports()
        assert (ROOT / "tests" / "contract" / filename).is_file()


def test_ac08_5_new_parser_needs_no_change_in_the_core(tmp_path: Path) -> None:
    class UpperCasePayeeParser:
        def supports(self, path: Path) -> bool:
            return path.suffix == ".custom"

        def parse(self, path: Path) -> list[RawTransaction]:
            from datetime import date
            from decimal import Decimal

            return [
                RawTransaction(date(2025, 1, 1), Decimal("-1.00"), path.read_text().upper(), "r")
            ]

    repo = memory.InMemoryTransactionRepository()
    use_case = ImportStatements(
        parsers=[UpperCasePayeeParser()],
        documents=memory.InMemoryDocumentStore(),
        transactions=repo,
    )
    file = tmp_path / "x.custom"
    file.write_text("hallo", encoding="utf-8")

    use_case.execute(ImportRequest(paths=[file]))

    assert [t.payee for t in repo.find()] == ["HALLO"]


def test_ac08_6_core_has_no_hidden_time_or_home_access() -> None:
    forbidden = re.compile(r"datetime\.now\(|date\.today\(|Path\.home\(|time\.time\(|os\.environ")
    offenders = [
        str(path.relative_to(ROOT))
        for layer in ("domain", "application")
        for path in (SRC / layer).rglob("*.py")
        if forbidden.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []


def test_ac11_13_web_adapter_depends_only_on_the_application_layer() -> None:
    import ast

    web = SRC / "adapters" / "driving" / "web"
    forbidden = ("taxa.adapters.driven", "taxa.bootstrap", "taxa.main", "taxa.domain.privacy")
    offenders = []
    for path in web.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            offenders += [f"{path.name}: {n}" for n in names if n.startswith(forbidden)]

    assert offenders == []
