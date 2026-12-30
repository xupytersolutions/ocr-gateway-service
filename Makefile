.PHONY: install dev build lint format format-check typecheck test check db-migrate db-revision db-rollback worker

install:
	uv sync --all-groups

dev:
	uv run uvicorn app.main:app --reload --host $${HOST:-0.0.0.0} --port $${PORT:-8012} --app-dir src

worker:
	uv run python -m app.worker.main

build:
	uv build

lint:
	uv run ruff check src tests

format:
	uv run ruff format src tests

format-check:
	uv run ruff format --check src tests

typecheck:
	uv run pyright

test:
	uv run pytest

check: lint format-check typecheck test

db-migrate:
	uv run alembic upgrade head

db-revision:
	uv run alembic revision --autogenerate -m "$(m)"

db-rollback:
	uv run alembic downgrade -1
