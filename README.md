[English](README.md) | [Tiếng Việt](README.vi.md)

# Binance Algorithmic Trading Bot

[![Version](https://img.shields.io/badge/version-v1.0.0-1d4ed8)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-047857)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688)](app/main.py)
[![CI](https://github.com/KinSred/binance-trading-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/KinSred/binance-trading-bot/actions/workflows/ci.yml)

Safety-first algorithmic trading engine, risk controller, and monitoring terminal for Binance Spot.

It ships with a zero-config Paper Simulation Mode (`APP_DEMO_MODE=true`), deterministic EMA/RSI/ATR strategy rules, hard decimal risk limits, a fail-closed AI trade reviewer, human-in-the-loop approval controls, and a built-in bilingual (`EN | VI`) web dashboard served directly from FastAPI. Live order routing is locked off by default (`LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`).

![Binance Algorithmic Trading Bot dark dashboard in English](docs/screenshots/dashboard-en.png)

## Key Features

- **Zero-config Paper Simulation Mode**: Runs out of the box with no PostgreSQL, Redis, or Binance API keys. `app/demo/simulator.py` executes the production `IndicatorEngine`, `StrategyEngine`, `RiskEngine`, `CircuitBreaker`, `BinanceRateLimiter`, and `ReconciliationService` against simulated `BTCUSDT`, `ETHUSDT`, and `SOLUSDT` candles across `15m`, `1h`, and `4h` timeframes.
- **Deterministic indicator and strategy pipeline**: Calculates `EMA(20)`, `EMA(50)`, `RSI(14)`, and `ATR(14)` on closed candles using Python `Decimal` arithmetic. Evaluates trend alignment, momentum entry zones (`RSI 50-68`), and exit triggers with human-readable rule reasons.
- **Hard risk engine and persistent Kill Switch**: Enforces `0.25%` risk per trade, `1.0%` daily loss lock, `5.0%` total drawdown Kill Switch, `10.0%` max position exposure, `1.5x ATR` stop loss, `2.0:1` target reward-to-risk ratio, and `1x` spot long-only limits. Resetting an active Kill Switch requires the explicit confirmation phrase `I CONFIRM RESET`.
- **Fail-closed AI Trade Reviewer**: Evaluates trade candidates with `CONFIRM`, `VETO`, or `ABSTAIN` verdicts against a `0.65` minimum confidence threshold. The reviewer receives no exchange credentials, cannot override Risk Engine sizing, and defaults to `HOLD` on timeouts, invalid schemas, or low confidence.
- **Human-in-the-loop execution safety**: Keeps `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`, and `HUMAN_APPROVAL_REQUIRED=true` by default. Enforces Testnet-only URLs, static AST checks blocking `POST/DELETE /api/v3/order` in `app/execution/gateway.py`, PostgreSQL atomic order deduplication (`INSERT ... ON CONFLICT DO NOTHING`), dual-transaction state persistence, and `SecretStr` redaction.
- **Built-in bilingual Web Control Dashboard**: Served at `/` and `/dashboard` with no frontend build step. Supports instant `EN | VI` switching, Dark and Light themes, HiDPI Canvas candlesticks with EMA20/EMA50 and Entry/SL/TP overlays, synchronized RSI(14)/ATR(14) strips, an operator approval queue, an order and intent blotter, reconciliation checks, and an audit feed.

## Screenshots

| Light theme (English) | Dark terminal (Vietnamese) |
| --- | --- |
| ![Light theme dashboard](docs/screenshots/dashboard-light-en.png) | ![Vietnamese dark dashboard](docs/screenshots/dashboard-vi.png) |

| AI Trade Reviewer & approval queue | Mobile layout (390px, Vietnamese) |
| --- | --- |
| ![AI Trade Reviewer panel](docs/screenshots/ai-reviewer-en.png) | <img src="docs/screenshots/dashboard-mobile-vi.png" alt="Mobile Vietnamese dashboard" width="320" /> |

## Architecture Overview

```mermaid
flowchart LR
    Market["Market Data (Demo Simulator or Binance Spot Testnet WS/REST)"] --> Ind["IndicatorEngine (EMA20, EMA50, RSI14, ATR14)"]
    Ind --> Strat["StrategyEngine (Deterministic Entry/Exit Rules)"]
    Strat --> AI["AI Trade Reviewer (Fail-Closed: CONFIRM / VETO / HOLD)"]
    AI --> Risk["RiskEngine & Kill Switch (Decimal Sizing & Drawdown Locks)"]
    Risk --> Queue["Human Approval Queue (TRADER / RISK_MANAGER)"]
    Queue --> Exec["Execution Pipeline (Preflight, Dedup, State Machine, Rate Limiter)"]
    Exec --> Recon["Reconciliation & Audit Feed"]
    Recon --> API["FastAPI Server (/api/v1/dashboard, /api/v1/admin, /docs)"]
    API --> UI["Built-in Bilingual Web Dashboard (EN / VI)"]
```

## Quick Start (Zero-Config Paper Simulation Mode)

### Prerequisites

- Python `3.12+`
- [`uv`](https://docs.astral.sh/uv/) package manager

### Install and run

```bash
git clone https://github.com/KinSred/binance-trading-bot.git
cd binance-trading-bot
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

You can also start the server through the CLI wrapper:

```bash
uv run python main.py --demo
```

`APP_DEMO_MODE=true` is enabled by default. Open these local URLs once Uvicorn starts:

- Web Control Dashboard: `http://127.0.0.1:8000/` (alias: `/dashboard`)
- OpenAPI Swagger UI: `http://127.0.0.1:8000/docs`
- Health check JSON: `http://127.0.0.1:8000/health` (alias: `/api/v1/health`)

In the dashboard, click **Step +1 bar** or enable **Auto-tick** to advance simulated candles, switch symbols (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`) and timeframes (`15m`, `1h`, `4h`), approve or reject pending proposals, run reconciliation, and test the pause and Kill Switch controls.

## Full Stack Setup (Docker, PostgreSQL & Redis)

Use Docker Compose when you want PostgreSQL 15, Redis 7, the FastAPI service, and the background market-data worker running together:

```bash
cp .env.example .env
docker compose up --build -d
```

To run Alembic database migrations or start the market-data worker locally against PostgreSQL and Redis:

```bash
uv run alembic upgrade head
uv run python -m app.worker
```

Stop the stack with:

```bash
docker compose down
```

## API Reference

### System & Dashboard Routes

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/`, `/dashboard` | Serves the built-in bilingual Web Control Dashboard |
| `GET` | `/docs`, `/redoc` | Interactive OpenAPI and ReDoc documentation |
| `GET` | `/health`, `/api/v1/health` | Service version, execution posture, pause, and Kill Switch status |
| `GET` | `/api/v1/dashboard/overview` | Portfolio equity, PnL, drawdown, tickers, and bot state |
| `GET` | `/api/v1/dashboard/candles` | Closed OHLCV bars, EMA20/EMA50/RSI14/ATR14 series, and active signals |
| `GET` | `/api/v1/dashboard/orders` | Open/closed positions, pending proposals, and execution intents |
| `GET` | `/api/v1/dashboard/reviews` | AI Trade Reviewer verdicts and fail-closed policy parameters |
| `GET` | `/api/v1/dashboard/risk` | Risk policy rules, drawdown gauges, circuit breaker, alerts, and audit log |
| `POST` | `/api/v1/dashboard/controls/pause` | Pause signal evaluation and order validation |
| `POST` | `/api/v1/dashboard/controls/resume` | Resume a paused pipeline |
| `POST` | `/api/v1/dashboard/controls/kill-switch/activate` | Engage the persistent Kill Switch (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/controls/kill-switch/reset` | Reset Kill Switch with confirmation phrase `I CONFIRM RESET` (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/proposals/{id}/approve` | Approve a pending proposal after fresh Risk Engine re-validation |
| `POST` | `/api/v1/dashboard/proposals/{id}/reject` | Reject a pending proposal with an operator reason |
| `POST` | `/api/v1/dashboard/simulate/tick` | Advance simulated candles by `1-10` steps (`APP_DEMO_MODE=true` only) |
| `POST` | `/api/v1/dashboard/simulate/reset` | Reset paper simulation state to its initial baseline (`APP_DEMO_MODE=true` only) |
| `POST` | `/api/v1/dashboard/reconcile` | Run balance and order reconciliation check |

PostgreSQL-backed operator routes are also mounted under `/api/v1/admin/*` (`/risk/status`, `/risk/decisions`, `/proposals`, `/kill-switch/*`, `/bot/*`). When `APP_DEMO_MODE=false`, all mutating control endpoints require constant-time `X-API-Key` verification plus `X-Operator-Id` and `X-Operator-Roles` (`TRADER` or `RISK_MANAGER`) headers.

## Configuration & Environment Variables

See [`.env.example`](.env.example) and [`app/config/settings.py`](app/config/settings.py) for the complete schema.

| Variable | Default | Description |
| --- | --- | --- |
| `APP_DEMO_MODE` | `true` | Enables local Paper Simulation Mode without external DB/exchange dependencies |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8000` | Bind host and port for Uvicorn |
| `DEMO_INITIAL_EQUITY` | `25000.0` | Starting paper equity in USDT for simulation sessions |
| `EXECUTION_MODE` | `DISABLED` | Execution gate (`DISABLED` or `VALIDATION_ONLY`; live modes blocked at startup) |
| `LIVE_TRADING_ENABLED` | `false` | Hard-locked `false` in `v1.0.0` validation safety posture |
| `HUMAN_APPROVAL_REQUIRED` | `true` | Requires explicit operator approval before execution intent creation |
| `ALLOW_LEVERAGE` / `ALLOW_SHORT` | `false` / `false` | Enforces 1x spot long-only operation |
| `RISK_PER_TRADE_PCT` | `0.25` | Max capital risked per trade (%) |
| `MAX_DAILY_LOSS_PCT` | `1.0` | Daily realized/unrealized loss lock threshold (%) |
| `MAX_TOTAL_DRAWDOWN_PCT` | `5.0` | Total peak-to-trough drawdown Kill Switch trigger (%) |
| `MAX_POSITION_VALUE_PCT` | `10.0` | Maximum single-position portfolio exposure (%) |
| `MAX_OPEN_POSITIONS` | `1` | Maximum concurrent open spot positions |
| `STOP_ATR_MULTIPLIER` | `1.5` | Stop-loss distance multiplier on `ATR(14)` |
| `MINIMUM_REWARD_RISK` | `1.5` | Minimum accepted reward-to-risk ratio |
| `TARGET_REWARD_RISK_RATIO` | `2.0` | Target take-profit reward-to-risk ratio |
| `AI_MINIMUM_CONFIDENCE` | `0.65` | Minimum AI verdict confidence before falling back to `HOLD` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_SERVER` / `POSTGRES_PORT` / `POSTGRES_DB` | `postgres` / `postgres` / `localhost` / `5432` / `trading_bot` | PostgreSQL connection settings (required when `APP_DEMO_MODE=false`) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis URL for background worker gap-repair locks |
| `BINANCE_REST_BASE_URL` | `https://testnet.binance.vision` | Binance Spot Testnet REST base URL (validated at startup) |
| `BINANCE_WS_STREAM_BASE_URL` | `wss://stream.testnet.binance.vision/ws` | Binance Spot Testnet WebSocket stream URL |
| `BINANCE_WS_API_BASE_URL` | `wss://ws-api.testnet.binance.vision/ws-api/v3` | Binance Spot Testnet WebSocket API URL |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | `""` | Binance Spot Testnet HMAC credentials (`SecretStr`, redacted in logs) |
| `OPENAI_API_KEY` | `""` | Optional OpenAI key for AI review; fails closed to `HOLD` when omitted |
| `SECRET_KEY` | dev placeholder | Operator API key secret (replace with a strong random value when `APP_DEMO_MODE=false`) |

## Testing & Quality Gates

Run the automated lint, strict typecheck, and unit test suite (`232` unit tests):

```bash
uv run ruff check .
uv run mypy app
uv run pytest tests/unit -ra
```

Or run all three via `Makefile`:

```bash
make check
```

To run PostgreSQL integration tests against the test container:

```bash
docker compose -f docker-compose.test.yml up -d postgres-test
uv run pytest tests/integration -ra
```

## Project Structure

```text
binance-trading-bot/
├── alembic/                 # Database migrations (PostgreSQL 15)
├── app/
│   ├── ai/                  # Fail-closed AI Trade Reviewer client & service
│   ├── api/                 # Operator auth & FastAPI v1 routes (dashboard + admin)
│   ├── config/              # Pydantic Settings with startup safety validators
│   ├── core/                # Shared domain utilities
│   ├── db/                  # Async SQLAlchemy engine & session helpers
│   ├── demo/                # Zero-config deterministic Paper Simulation Engine
│   ├── execution/           # Gateway, preflight, dedup, state machine, rate limiter, reconciliation
│   ├── indicators/          # Decimal EMA, RSI, ATR indicator engine
│   ├── market_data/         # Binance REST/WS clients, validator, backfill & gap repair
│   ├── models/              # SQLAlchemy ORM models
│   ├── risk/                # RiskEngine, CircuitBreaker, KillSwitch & approval service
│   ├── strategy/            # Deterministic entry/exit strategy engine
│   ├── web/                 # Built-in bilingual HTML/CSS/JS control dashboard
│   ├── main.py              # FastAPI application entrypoint
│   └── worker.py            # Async market-data & strategy worker
├── docs/
│   ├── screenshots/         # Verified desktop/mobile EN & VI dashboard screenshots
│   └── *.md                 # ADRs, risk policy, and security notes
├── scripts/                 # Phase 5A PostgreSQL & Testnet verification scripts
├── tests/                   # 232 unit tests + PostgreSQL integration tests
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── main.py                  # CLI launcher (`uv run python main.py --demo`)
└── pyproject.toml
```

## Security & Financial Risk Disclaimer

> **Warning: Financial Risk & Execution Locks**
> Cryptocurrency trading carries substantial risk of capital loss. This software is provided as-is under the MIT License with no warranty or guarantee of profitability.
>
> - By default, `APP_DEMO_MODE=true`, `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`, and `HUMAN_APPROVAL_REQUIRED=true`. No real Binance orders are sent.
> - Never commit `.env` files, private API keys, or secrets to version control.
> - Never enable withdrawal, margin, or futures permissions on any API key connected to this software.
> - Read [`SECURITY.md`](SECURITY.md) for the complete security architecture, credential hygiene rules, and private vulnerability reporting instructions.

## Contributing & License

Contributions are welcome. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request, and check [`CHANGELOG.md`](CHANGELOG.md) for version history.

Licensed under the [MIT License](LICENSE).
