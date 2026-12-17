[English](README.md) | [Tiếng Việt](README.vi.md)

# EzQuant

*Part of the [EzManager](https://ezmanager.info.vn/) Ecosystem · formerly `binance-trading-bot`*

[![Version](https://img.shields.io/badge/version-v1.2.0-ca8a04)](CHANGELOG.md)
[![Ecosystem](https://img.shields.io/badge/EzManager-Ecosystem-1d4ed8)](https://ezmanager.info.vn/)
[![License: MIT](https://img.shields.io/badge/license-MIT-047857)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688)](app/main.py)
[![CI](https://github.com/KinSred/ez-quant/actions/workflows/ci.yml/badge.svg)](https://github.com/KinSred/ez-quant/actions/workflows/ci.yml)

EzQuant is a safety-first algorithmic trading engine, risk controller, historical backtesting lab, and monitoring terminal compatible with Binance Spot (part of the [EzManager](https://ezmanager.info.vn/) ecosystem).

Run it immediately in zero-config Paper Simulation Mode (`APP_DEMO_MODE=true`) or connect it to PostgreSQL 15 and Redis 7 through the unified control backend. The system combines configurable EMA/RSI/ATR strategy rules, hard Python `Decimal` risk guardrails, a fail-closed OpenAI structured-output reviewer, server-side scoped RBAC approvals, Prometheus metrics, SSE live updates, outbound webhook alerts, and a built-in bilingual (`EN | VI`) web dashboard served directly from FastAPI. Live order routing stays locked off by default (`LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`).

![EzQuant dark dashboard in English with Q1 Sovereign Gold branding](docs/screenshots/dashboard-en.png)

## Key Features

- **Zero-config Paper Simulation Mode & Unified Control Backend**: Start locally with no PostgreSQL, Redis, or Binance credentials. `TradingControlBackend` (`app/services/control_service.py`) routes `/health` and `/api/v1/dashboard/*` to `DemoControlBackend` when `APP_DEMO_MODE=true` and `PostgresControlBackend` when `APP_DEMO_MODE=false`. Paper mode executes the production `IndicatorEngine`, `StrategyEngine`, `RiskEngine`, `CircuitBreaker`, `BinanceRateLimiter`, and `ReconciliationService` across `BTCUSDT`, `ETHUSDT`, and `SOLUSDT` (`15m`, `1h`, `4h`), with optional read-only live spot price refreshes via `PublicMarketDataClient` (**Sync Live Prices**).
- **Historical Backtesting Lab (CLI, API & Web UI)**: Reuse the production `IndicatorEngine`, `StrategyRegistry`, and `RiskEngine` on deterministic offline candles (`source="synthetic"`) or read-only Binance public klines (`source="public"`, `/api/v3/klines` with clean offline fallback). Inspect `Decimal` Total Return, Net PnL, Win Rate, Profit Factor, Max Drawdown, Sharpe Ratio, Expectancy, Avg R-Multiple, HiDPI Canvas Equity Curve, and full Trade History from `main.py backtest`, `POST /api/v1/dashboard/backtest`, or the **Backtest Lab** dashboard tab.
- **Configurable Strategy Registry & Deterministic Pipeline**: Calculate `EMA(20)`, `EMA(50)`, `RSI(14)`, and `ATR(14)` on closed candles in `Decimal` arithmetic. `StrategyRegistry` (`app/strategy/registry.py`) exposes configurable `ema_fast`, `ema_slow`, `rsi_min`, `rsi_max`, `stop_atr_mult`, and `target_rr` parameters (defaulting deterministically to `20/50/50/68/1.5/2.0`) through `GET /api/v1/dashboard/strategies`.
- **Hard Risk Engine, Kill Switch & Complete Worker Pipeline**: Enforce `0.25%` risk per trade, `1.0%` daily loss lock, `5.0%` total drawdown Kill Switch, `10.0%` max position exposure, `1.5x ATR` stop loss, `2.0:1` target reward-to-risk ratio, and `1x` spot long-only limits. Resetting an active Kill Switch requires the confirmation phrase `I CONFIRM RESET`. `MarketDataWorker` (`app/worker.py`) loads open PostgreSQL `PositionContext`, evaluates signals through the AI reviewer, and routes confirmed verdicts (`confidence >= 0.65`) through `ApplicationRiskService` to size and persist `PENDING_APPROVAL` trade proposals and audit events.
- **Fail-Closed AI Trade Reviewer**: `OpenAIReviewerClient` (`app/ai/client.py`) calls the OpenAI SDK structured-output API (`client.responses.parse(..., text_format=AIReviewerOutput, store=False)`) with closed-candle indicator context (`close`, `ema20`, `ema50`, `rsi14`, `atr14`). Without `OPENAI_API_KEY`, the worker uses `FailClosedNoKeyReviewerClient` (`ABSTAIN` -> `HOLD`). The reviewer receives no exchange credentials and cannot modify Risk Engine sizing.
- **Server-Side Scoped RBAC & Execution Safety Locks**: Keep `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`, and `HUMAN_APPROVAL_REQUIRED=true` by default. Non-demo and production startups fail fast if `SECRET_KEY` is still a placeholder or shorter than 32 characters. `app/api/auth.py` derives roles strictly server-side using constant-time comparison against `TRADER_API_KEY` (`["TRADER"]`) and `RISK_MANAGER_API_KEY` (`["TRADER", "RISK_MANAGER"]`), blocking client `X-Operator-Roles` privilege escalation. Static AST tests forbid `POST/DELETE /api/v3/order` in `app/execution/gateway.py`, and `POST /api/v1/admin/proposals/{proposal_id}/approve` re-validates proposals against fresh PostgreSQL context.
- **Observability, SSE Streaming & Outbound Alerts**: Scrape Prometheus text metrics at `GET /metrics` (`text/plain; version=0.0.4`), stream real-time dashboard updates over Server-Sent Events (`GET /api/v1/dashboard/stream`) with graceful polling fallback, and dispatch non-blocking Telegram, Discord, or generic webhook alerts (`app/notifications/webhooks.py`) with 5-second timeouts and secret redaction.
- **Built-in Bilingual Web Control Dashboard**: Served at `/` and `/dashboard` with zero frontend build step. Supports instant `EN | VI` switching, Dark and Light themes, HiDPI Canvas candlesticks with EMA20/EMA50 and Entry/SL/TP overlays, synchronized RSI(14)/ATR(14) strips, the Backtest Lab tab, operator approval queue, order blotter, reconciliation checks, and an audit feed.

## Screenshots

### Historical Backtest Lab (Equity Curve, KPIs & Trade Log)

![EzQuant Historical Backtest Lab tab showing parameters, KPI cards, equity curve, and trade log](docs/screenshots/backtest-lab-en.png)

| Light theme (English) | Dark terminal (Vietnamese) |
| --- | --- |
| ![EzQuant light theme dashboard in English](docs/screenshots/dashboard-light-en.png) | ![EzQuant dark dashboard in Vietnamese](docs/screenshots/dashboard-vi.png) |

| AI Trade Reviewer & approval queue | Mobile layout (390px, Vietnamese) |
| --- | --- |
| ![EzQuant AI Trade Reviewer panel and approval queue](docs/screenshots/ai-reviewer-en.png) | <img src="docs/screenshots/dashboard-mobile-vi.png" alt="EzQuant mobile Vietnamese dashboard" width="320" /> |

## Architecture Overview

```mermaid
flowchart LR
    Market["Market Data (Demo Simulator, Binance Testnet WS/REST, Read-Only Public Klines)"] --> Ind["IndicatorEngine (EMA20, EMA50, RSI14, ATR14)"]
    Ind --> Strat["StrategyRegistry (Configurable EMA/RSI Rules)"]
    Strat --> Backtest["BacktestEngine (CLI + API + Equity Curve)"]
    Strat --> AI["AI Trade Reviewer (OpenAI responses.parse / Fail-Closed HOLD)"]
    AI --> Risk["RiskEngine & Kill Switch (Decimal Sizing & Drawdown Locks)"]
    Risk --> Queue["Human Approval Queue (Server-Side Scoped RBAC)"]
    Queue --> Exec["Execution Pipeline (Preflight, Dedup, State Machine, Reconciliation)"]
    Exec --> Backend["TradingControlBackend (DemoControlBackend / PostgresControlBackend)"]
    Backend --> API["FastAPI Server (/api/v1/dashboard, /api/v1/admin, /stream, /metrics, /docs)"]
    Backend --> Alerts["WebhookNotifier (Telegram, Discord, Generic JSON)"]
    API --> UI["Built-in Bilingual Web Dashboard & Backtest Lab (EN / VI)"]
```

## Quick Start (Zero-Config Paper Simulation Mode)

### Prerequisites

- Python `3.12+`
- [`uv`](https://docs.astral.sh/uv/) package manager

### Install and run

```bash
git clone https://github.com/KinSred/ez-quant.git
cd ez-quant
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

You can also start the server through the CLI wrapper:

```bash
uv run python main.py --demo
```

`APP_DEMO_MODE=true` is enabled by default. Open these local URLs once Uvicorn starts:

- Web Control Dashboard & Backtest Lab: `http://127.0.0.1:8000/` (alias: `/dashboard`)
- OpenAPI Swagger UI: `http://127.0.0.1:8000/docs`
- Health check JSON: `http://127.0.0.1:8000/health` (alias: `/api/v1/health`)
- Prometheus metrics: `http://127.0.0.1:8000/metrics`

In the dashboard, click **Step +1 bar** or enable **Auto-tick** to advance simulated candles, click **Sync Live Prices** to pull read-only Binance public spot prices into the paper ledger, open the **Backtest Lab** tab to run parameter sweeps, approve or reject pending proposals, run reconciliation, and test the pause and Kill Switch controls.

### Run the CLI Historical Backtester

Run deterministic offline backtests or fetch read-only Binance public spot candles straight from the terminal:

```bash
# Offline deterministic dataset (zero network required)
uv run python main.py backtest --symbol BTCUSDT --timeframe 1h --bars 300 --source synthetic

# Read-only public Binance klines with custom EMA/RSI/R:R parameters and JSON output
uv run python main.py backtest --symbol ETHUSDT --timeframe 4h --bars 250 --source public --ema-fast 18 --ema-slow 48 --target-rr 2.2 --json
```

## Full Stack Setup (Docker, PostgreSQL & Redis)

`docker-compose.yml` defines PostgreSQL 15, Redis 7, a one-shot `migrate` service (`alembic upgrade head`), the FastAPI `api` service, and the background `worker` service (`api` and `worker` wait for `migrate` to complete). Local development `--reload` and source mounts live in `docker-compose.override.yml`:

```bash
cp .env.example .env
docker compose up --build -d
```

For production-like runs without dev overrides, set `APP_DEMO_MODE=false`, configure a 32+ character `SECRET_KEY` alongside `TRADER_API_KEY` and `RISK_MANAGER_API_KEY`, and pass `-f docker-compose.yml`:

```bash
docker compose -f docker-compose.yml up --build -d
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
| `GET` | `/`, `/dashboard` | Serves the built-in bilingual Web Control Dashboard and Backtest Lab |
| `GET` | `/docs`, `/redoc` | Interactive OpenAPI and ReDoc documentation |
| `GET` | `/health`, `/api/v1/health` | Service version, execution posture, pause, and Kill Switch status |
| `GET` | `/metrics` | Prometheus text exposition format (`0.0.4`) for HTTP and trading counters |
| `GET` | `/api/v1/dashboard/overview` | Portfolio equity, PnL, drawdown, tickers, and bot state |
| `GET` | `/api/v1/dashboard/candles` | Closed OHLCV bars, EMA20/EMA50/RSI14/ATR14 series, and active signals |
| `GET` | `/api/v1/dashboard/orders` | Open/closed positions, pending proposals, and execution intents |
| `GET` | `/api/v1/dashboard/reviews` | AI Trade Reviewer verdicts and fail-closed policy parameters |
| `GET` | `/api/v1/dashboard/risk` | Risk policy rules, drawdown gauges, circuit breaker, alerts, and audit log |
| `GET` | `/api/v1/dashboard/strategies` | Registered strategies and configurable parameter metadata |
| `POST` | `/api/v1/dashboard/backtest` | Execute historical backtest (`synthetic` or read-only `public` candles) |
| `GET` | `/api/v1/dashboard/stream` | Server-Sent Events (SSE) live dashboard overview stream |
| `POST` | `/api/v1/dashboard/market/sync-public` | Refresh Paper Mode spot prices from read-only public Binance tickers |
| `POST` | `/api/v1/dashboard/controls/pause` | Pause signal evaluation and order validation |
| `POST` | `/api/v1/dashboard/controls/resume` | Resume a paused pipeline |
| `POST` | `/api/v1/dashboard/controls/kill-switch/activate` | Engage the persistent Kill Switch (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/controls/kill-switch/reset` | Reset Kill Switch with confirmation phrase `I CONFIRM RESET` (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/proposals/{id}/approve` | Approve a pending proposal after fresh Risk Engine re-validation |
| `POST` | `/api/v1/dashboard/proposals/{id}/reject` | Reject a pending proposal with an operator reason |
| `POST` | `/api/v1/dashboard/simulate/tick` | Advance simulated candles by `1-10` steps (`APP_DEMO_MODE=true` only) |
| `POST` | `/api/v1/dashboard/simulate/reset` | Reset paper simulation state to its initial baseline (`APP_DEMO_MODE=true` only) |
| `POST` | `/api/v1/dashboard/reconcile` | Run balance and order reconciliation check |

PostgreSQL-backed operator routes are also mounted under `/api/v1/admin/*` (`/risk/status`, `/risk/decisions`, `/proposals`, `/proposals/{proposal_id}`, `/proposals/{proposal_id}/approve`, `/proposals/{proposal_id}/reject`, `/bot/kill`, `/bot/kill/reset`, `/bot/pause`, `/bot/resume`, `/audit-events`, `/alerts`). When `APP_DEMO_MODE=false`, all mutating control endpoints verify `X-API-Key` in constant time against server-side scoped keys (`TRADER_API_KEY` or `RISK_MANAGER_API_KEY`, with least-privilege `TRADER`-only fallback on `SECRET_KEY` when scoped keys are unset) plus `X-Operator-Id`. Client `X-Operator-Roles` headers cannot escalate a `TRADER` key to `RISK_MANAGER`.

## Configuration & Environment Variables

See [`.env.example`](.env.example) and [`app/config/settings.py`](app/config/settings.py) for the complete schema.

| Variable | Default | Description |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Runtime environment (`development`, `staging`, `production`) |
| `APP_DEMO_MODE` | `true` | Enables local Paper Simulation Mode without external DB/exchange dependencies |
| `APP_PAPER_LIVE_FEED` | `false` | Optional startup toggle for read-only public price feed awareness in Paper Mode |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8000` | Bind host and port for Uvicorn |
| `DEMO_INITIAL_EQUITY` | `25000.0` | Starting paper equity in USDT for simulation sessions |
| `EXECUTION_MODE` | `DISABLED` | Execution gate (`DISABLED` or `VALIDATION_ONLY`; live modes blocked at startup) |
| `LIVE_TRADING_ENABLED` | `false` | Hard-locked `false` in `v1.2.0` safety posture |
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
| `PUBLIC_MARKET_DATA_BASE_URL` | `https://data-api.binance.vision` | Read-only public Binance endpoint for backtests and Paper price sync |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | `""` | Binance Spot Testnet HMAC credentials (`SecretStr`, redacted in logs) |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | `""` / `o3-mini` | Optional OpenAI key and model for AI review; fails closed to `ABSTAIN`/`HOLD` when omitted |
| `SECRET_KEY` | dev placeholder | Core secret key (must be a non-default 32+ char string when `APP_DEMO_MODE=false` or `ENVIRONMENT=production`) |
| `TRADER_API_KEY` / `RISK_MANAGER_API_KEY` | `""` / `""` | Server-side scoped RBAC keys granting `["TRADER"]` and `["TRADER", "RISK_MANAGER"]` |
| `WEBHOOK_URL` / `DISCORD_WEBHOOK_URL` | `""` / `""` | Optional generic JSON or Discord alert webhook URLs (`SecretStr`, redacted in logs) |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | `""` / `""` | Optional Telegram Bot API credentials for outbound risk/Kill Switch alerts |
| `WEBHOOK_TIMEOUT_SECONDS` | `5.0` | Non-blocking HTTP timeout for outbound webhook delivery |

## Testing & Quality Gates

GitHub Actions CI runs two jobs on every push and pull request: `quality-gate` (lockfile check, Ruff, strict Mypy, 252 unit tests) and `integration-tests` (PostgreSQL 15 service container, Alembic migrations, PostgreSQL integration suite).

Run the local lockfile check, lint, strict typecheck, and unit test suite (`252` unit tests):

```bash
uv lock --check
uv run ruff check .
uv run mypy app
uv run pytest tests/unit -ra
```

Or run lint, typecheck, and unit tests via `Makefile`:

```bash
make check
```

To run PostgreSQL integration tests against the test container:

```bash
docker compose -f docker-compose.test.yml up -d postgres-test
uv run alembic upgrade head
uv run pytest tests/integration -ra -k "not binance_testnet"
```

## Project Structure

```text
ez-quant/
├── .github/                 # CI workflows (quality-gate + Postgres integration-tests), templates, Dependabot
├── alembic/                 # Database migrations (PostgreSQL 15)
├── app/
│   ├── ai/                  # Fail-closed OpenAI responses.parse client & AI Trade Reviewer service
│   ├── api/                 # Server-side scoped RBAC auth & FastAPI v1 routes (dashboard + admin)
│   ├── backtest/            # Deterministic Historical Backtesting Engine (synthetic & public klines)
│   ├── config/              # Pydantic Settings with startup safety & SECRET_KEY validators
│   ├── core/                # Shared domain utilities & PrometheusMetrics exposition
│   ├── db/                  # Async SQLAlchemy engine & session helpers
│   ├── demo/                # Zero-config deterministic Paper Simulation Engine
│   ├── execution/           # Gateway, preflight, dedup, state machine, rate limiter, reconciliation
│   ├── indicators/          # Decimal EMA, RSI, ATR indicator engine
│   ├── market_data/         # Binance Testnet REST/WS clients, read-only public feed, gap repair
│   ├── models/              # SQLAlchemy ORM models
│   ├── notifications/       # Non-blocking Telegram, Discord & generic WebhookNotifier
│   ├── risk/                # RiskEngine, CircuitBreaker, KillSwitch & approval service
│   ├── services/            # Unified TradingControlBackend (Demo & PostgreSQL implementations)
│   ├── strategy/            # Configurable BaseStrategy, StrategyRegistry & deterministic rules
│   ├── web/                 # Built-in bilingual HTML/CSS/JS control dashboard & Backtest Lab
│   ├── main.py              # FastAPI entrypoint (/metrics, /health, /docs, /dashboard, /favicon.ico)
│   └── worker.py            # Async market-data, AI review, risk sizing & TradeProposal worker
├── docs/
│   ├── screenshots/         # Verified desktop/mobile EN & VI dashboard & Backtest Lab screenshots
│   └── *.md                 # ADRs (incl. ADR-006), risk policy, and Phase 5A verification notes
├── scripts/                 # Phase 5A PostgreSQL & Testnet verification scripts
├── tests/                   # 252 unit tests + PostgreSQL integration tests
├── Dockerfile
├── docker-compose.yml       # Production-ready stack with one-shot migrate init service
├── docker-compose.override.yml # Local dev auto-reload & source bind mounts
├── Makefile
├── main.py                  # CLI launcher (`main.py --demo` and `main.py backtest`)
└── pyproject.toml
```

## Security & Financial Risk Disclaimer

> **Warning: Financial Risk & Execution Locks**
> Cryptocurrency trading carries substantial risk of capital loss. This software is provided as-is under the MIT License with no warranty or guarantee of profitability.
>
> - By default, `APP_DEMO_MODE=true`, `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`, and `HUMAN_APPROVAL_REQUIRED=true`. No real Binance orders are sent.
> - Never commit `.env` files, private API keys, or secrets to version control.
> - Never enable withdrawal, margin, or futures permissions on any API key connected to this software.
> - Read [`SECURITY.md`](SECURITY.md) for the complete security architecture, server-side scoped RBAC rules, credential redaction guarantees, and private vulnerability reporting instructions.

## Contributing & License

Contributions are welcome. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request, and check [`CHANGELOG.md`](CHANGELOG.md) for version history.

Licensed under the [MIT License](LICENSE).

## EzManager Ecosystem

EzQuant is part of the **[EzManager](https://ezmanager.info.vn/)** software ecosystem:

| Product | Focus | Link |
| --- | --- | --- |
| **EzManager Hub** | Ecosystem overview, product catalog & contact | [ezmanager.info.vn](https://ezmanager.info.vn/) |
| **EzResort** | Boutique hotel & resort operations platform | [ezresort.info.vn](https://ezresort.info.vn/) |
| **EzPOS** | Free offline desktop POS for retail & F&B | [KinSred/ezpos-app](https://github.com/KinSred/ezpos-app) |
| **EzArrivals** | Independent Vietnam airport flight arrivals tracker | [arrivals.io.vn](https://arrivals.io.vn/) |
| **EzDistribution** | B2B wholesale & warehouse operations (EzManager Ecosystem) | Direct onboarding via [EzManager](https://ezmanager.info.vn/) |
| **EzBook** | Venue & court booking operations | [KinSred/ez-book](https://github.com/KinSred/ez-book) |
| **EzRecon** | Local-first Vietnamese bank reconciliation workbench | [KinSred/ez-recon](https://github.com/KinSred/ez-recon) ([Live Demo](https://kinsred.github.io/ez-recon/)) |
| **EzQuant** | Safety-first algorithmic trading & risk terminal (this repo) | [KinSred/ez-quant](https://github.com/KinSred/ez-quant) |
