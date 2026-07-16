.PHONY: setup check lint fmt types test

## Install deps into .venv
setup:
	uv sync

## Lint + typecheck + tests
check: lint types test

lint:
	uv run ruff check .
	uv run ruff format --check .

## Autofix + format
fmt:
	uv run ruff check --fix .
	uv run ruff format .

types:
	uv run pyright

test:
	uv run pytest
