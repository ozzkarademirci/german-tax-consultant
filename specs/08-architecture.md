# 08 – Architecture (hexagonal + SOLID)

## Layers
`adapters → application → domain`. Dependencies point inward only. `bootstrap.py` is the composition root and the only module that knows concrete adapter classes.

- **domain**: entities and pure functions; standard library only.
- **application**: use cases (driving/inbound ports) and `ports/driven.py` (Protocols for everything the core needs from the outside world). Free of I/O libraries.
- **adapters/driving**: CLI and web (spec 11); desktop later. Contain no business logic.
- **adapters/driven**: filesystem, JSON repositories, CSV/PDF parsers, Ollama, YAML catalog, CSV exporter.

## Acceptance criteria
- AC-08.1 `import-linter` fails the build if `domain` imports `application`, `adapters`, or any third-party library.
- AC-08.2 `import-linter` fails the build if `application` imports `adapters` or an I/O library (httpx, typer, pdfplumber, yaml).
- AC-08.3 Every use case is a class with a single public `execute(request) -> response` method taking/returning DTOs from `application/dto.py`.
- AC-08.4 Every driven port has an in-memory fake in `tests/fakes` implementing all its methods; stateful ports (document store, repositories) additionally have a contract suite in `tests/contract` run against the fake and each real adapter.
- AC-08.5 Adding a parser, LLM provider, or UI requires no change inside `application` or `domain`.
- AC-08.6 No hidden time or path access in the core: time via `Clock` port, paths via config.

## SOLID checklist (applied during each refactor step)
- S: one reason to change per module.
- O: extend by adding adapters, not by editing use cases.
- L: adapters pass the shared contract tests.
- I: small role-based ports; no god interface; no generic `Repository[T]`.
- D: use cases depend on Protocols; wiring only in `bootstrap.py`.
