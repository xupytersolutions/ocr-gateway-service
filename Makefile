.PHONY: install dev build lint format format-check typecheck test check db-migrate db-revision db-rollback

install:
	uv sync --all-groups

dev:
	uv run uvicorn app.main:app --reload --host $${HOST:-0.0.0.0} --port $${PORT:-8012} --app-dir src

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
	@echo "no migrations configured (add alembic and wire this target)"

db-revision:
	@echo "no migrations configured (add alembic and wire this target)"

db-rollback:
	@echo "no migrations configured (add alembic and wire this target)"
