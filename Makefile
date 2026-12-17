.PHONY: install lint format typecheck test test-integration check migrate makemigrations migration-check run demo run-worker docker-up docker-down

install:
	uv sync

lint:
	uv run ruff check .

format:
	uv run ruff format .

typecheck:
	uv run mypy app

test:
	uv run pytest tests/unit -ra

test-integration:
	uv run pytest tests/integration -ra

check: lint typecheck test

migrate:
	uv run alembic upgrade head

makemigrations:
	uv run alembic revision --autogenerate -m "auto"

migration-check:
	uv run alembic check

demo:
	APP_DEMO_MODE=true uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

run:
	uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

run-worker:
	uv run python -m app.worker

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
