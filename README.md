# Binance Algorithmic Trading Bot

An advanced, highly concurrent, and strictly validated algorithmic trading bot built for the Binance Spot market. 

**Current Status**: Phase 5A - Local Quality Gate Passed. Operational Verification Pending. (Core exchange gateway and test-order validation complete. Production matching-engine capabilities are strictly locked).

## Features

- **Strict Preflight Validation**: Evaluates dynamic context (account equity, asset allocations, and open orders) before reaching the exchange gateway to ensure absolute safety and rule compliance.
- **Atomic Deduplication**: Uses PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` for true atomicity, preventing duplicate order execution.
- **Robust State Machine**: Ensures durability across system crashes. The dual-transaction pattern preserves state around external API calls, intelligently handling `UNKNOWN` network states for manual reconciliation.
- **Concurrent Rate Limiting**: Global `asyncio.Condition` based rate limiter to handle Binance 429 cooldowns and gracefully pause on 418 IP bans.
- **WebSocket Data Streams**: Seamless real-time integration with Binance Spot Testnet using HMAC-SHA256 signature subscriptions.
- **AI Review Integration**: Pluggable AI Reviewer architecture intended for continuous strategy evaluation.

## Architecture & Tech Stack

- **Language**: Python 3.12+
- **Database**: PostgreSQL 15 (via SQLAlchemy & Asyncpg) + Alembic for migrations
- **Caching & Locking**: Redis
- **Testing**: Pytest with full `pytest-asyncio`, `pytest-cov`, and `MagicMock` usage (Target coverage > 95%).
- **Package Manager**: `uv`

## Project Structure

- `/app`: Core application logic (execution, market data, indicators, strategy, AI reviewer).
  - `/execution`: Exchange gateway, state machine, deduplication, filters, preflight, stream clients.
- `/tests`: Comprehensive test suite (Unit & Integration tests).
- `/scripts`: Shell scripts for CI/CD and operational verification.
- `docker-compose.yml` / `docker-compose.test.yml`: Dockerized infrastructure for Postgres and Redis.
- `Makefile`: Commands for running the application and tests.

## Setup & Installation

### Prerequisites
- Docker & Docker Compose
- `uv` (Fast Python package manager)
- Python 3.12

### 1. Environment Configuration
Copy the example environment file and configure it:
```bash
cp .env.example .env.local
```
*(For Binance Testnet, configure `.env.testnet.local` with your HMAC credentials).*

### 2. Infrastructure
Start the required databases (PostgreSQL and Redis):
```bash
docker compose up -d
```
For integration tests, start the test environment:
```bash
docker compose -f docker-compose.test.yml up -d postgres-test
```

### 3. Database Migrations
Run Alembic to upgrade the database schema:
```bash
uv run alembic upgrade head
```

## Running the Application

To run the main trading worker (currently listening to testnet streams):
```bash
uv run main.py
```

## Testing & Verification

The system maintains a strict branch coverage requirement (>90% globally, >95% for core modules).

Run the full test suite:
```bash
uv run pytest -q -ra
```

Run tests with coverage:
```bash
uv run pytest --cov=app --cov-branch --cov-report=term-missing
```

### Operational Verification

To verify the system against the real testnet or local postgres (Phase 5A requirement):
```bash
./scripts/verify_phase5a_postgres.sh
./scripts/verify_phase5a_testnet.sh
```

## Safety & Disclaimers

- **VALIDATION ONLY**: By default, this system operates in `VALIDATION_ONLY` mode. Real money trading is heavily restricted.
- Never commit actual Binance API keys or secrets to the repository. Use environment variables.
