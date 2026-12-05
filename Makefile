.PHONY: check test lint types arch trace fmt serve

check: lint types arch test trace

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff check --fix .
	uv run ruff format .

types:
	uv run mypy

arch:
	uv run lint-imports

test:
	uv run pytest --cov=taxa --cov-report=term-missing

trace:
	uv run python scripts/check_traceability.py

serve:
	uv run taxa serve
