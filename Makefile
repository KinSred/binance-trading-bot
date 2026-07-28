.PHONY: install lint test test-integration migrate run run-worker docker-up docker-down backtest format typecheck

install:
	uv sync

lint:
	uv run ruff check .

format:
	uv run ruff format .

typecheck:
	uv run mypy app

test:
	uv run pytest tests/unit

test-integration:
	uv run pytest tests/integration

migrate:
	uv run alembic upgrade head

makemigrations:
	uv run alembic revision --autogenerate -m "auto"

migration-check:
	uv run alembic check

run:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

run-worker:
	python -m app.worker

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down

backtest:
	python -m app.backtest.run
