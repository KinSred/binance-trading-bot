# Changelog

All notable changes to **EzQuant** (`KinSred/ez-quant`, formerly `binance-trading-bot`) are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0] - 2026-12-17

### Changed
- **EzQuant Brand Identity & EzManager Ecosystem Integration**: Rebranded the repository, Python distribution (`ez-quant`), CLI/FastAPI metadata, and bilingual Web Control Dashboard to **EzQuant** (part of the [EzManager](https://ezmanager.info.vn/) Ecosystem) using the **Q1 Sovereign Gold (`#CA8A04`) Shielded Pulse** brand kit while keeping Python package imports (`app.*`) 100% backwards-compatible.
- **Multi-Device Icons, Manifest & SEO Hygiene**: Shipped `app-icon.svg`, `logo-mark.svg`, `logo-mark-dark.svg`, multi-size PNG favicons (`16x16`, `32x32`, `48x48`), `/favicon.ico`, `apple-touch-icon-180.png`, PWA `icon-192.png` / `icon-512.png` / `icon-maskable-512.png`, `manifest.webmanifest`, `og-card-1200x630.png`, and `/robots.txt`, wired `16x16` and `32x32` PNG favicons in `app/web/index.html`, and removed unreferenced redundant vector duplicates.
- **Documentation, Governance & Community Files**: Updated `README.md` (EN), `README.vi.md` (VI), `CONTRIBUTING.md`, `SECURITY.md`, and `.github/ISSUE_TEMPLATE/*` to `KinSred/ez-quant`, added the matching **EzManager Ecosystem** table to both READMEs, grouped Dependabot `uv` (minor/patch) and `github-actions` updates, and refreshed all 6 desktop/mobile screenshots in `docs/screenshots/` under the EzQuant Q1 Sovereign Gold theme.

### Fixed
- **PostgreSQL 15 Integration Tests & Migration Downgrade Ordering**: Fixed integration test isolation and Alembic downgrade table drop order so both `quality-gate` and PostgreSQL 15 `integration-tests` CI jobs pass cleanly.

## [1.1.0] - 2026-12-17

### Added
- **Unified Trading Control Service (`app/services/control_service.py`)**: Introduced `TradingControlBackend` with both `DemoControlBackend` (`APP_DEMO_MODE=true`) and `PostgresControlBackend` (`APP_DEMO_MODE=false`) reading and mutating real PostgreSQL tables across `/health` and `/api/v1/dashboard/*`.
- **Real PostgreSQL Proposal Approval (`app/api/v1/endpoints/admin.py`)**: Replaced the `HTTP 501` stub on `POST /api/v1/admin/proposals/{proposal_id}/approve` with fresh PostgreSQL candle, indicator, portfolio, and exchange-rule context loading wired to `ProposalApprovalService.approve_proposal()`.
- **Complete `MarketDataWorker` Pipeline (`app/worker.py`)**: Connected real open `PositionContext` reads from PostgreSQL, live `OpenAIReviewerClient` (with `FailClosedNoKeyReviewerClient` returning `ABSTAIN`/`HOLD` when `OPENAI_API_KEY` is unconfigured), and automated `ApplicationRiskService.process_signal()` routing after confirmed AI reviews to size and persist `TradeProposal` (`PENDING_APPROVAL`) and `AuditEvent` records.
- **Strategy Plugin Registry (`app/strategy/registry.py`)**: Added `BaseStrategy`, `StrategyParams`, `EmaRsiTrendStrategy`, and `StrategyRegistry` exposing configurable `ema_fast`, `ema_slow`, `rsi_min`, `rsi_max`, `stop_atr_mult`, and `target_rr` (defaulting deterministically to `20/50/50/68/1.5/2.0`) plus `GET /api/v1/dashboard/strategies`.
- **Historical Backtesting Engine (`app/backtest/engine.py`)**: Reuses production `IndicatorEngine`, `StrategyRegistry`, and `RiskEngine` on deterministic offline synthetic candles (`source="synthetic"`) or read-only Binance public klines (`source="public"`, `/api/v3/klines` with clean offline fallback). Computes `Decimal` Total Return, Net PnL, Win Rate, Profit Factor, Max Drawdown, Sharpe Ratio, Expectancy, Avg R-Multiple, Equity Curve, and Trade Log via CLI (`uv run python main.py backtest`) and API (`POST /api/v1/dashboard/backtest`).
- **Read-Only Public Market Data Feed (`app/market_data/public_feed.py`)**: Added `PublicMarketDataClient` and `POST /api/v1/dashboard/market/sync-public` to optionally synchronize live public Binance spot prices into Paper Simulation Mode while keeping `LIVE_TRADING_ENABLED=false` hard-locked.
- **Observability, SSE Streaming & Webhook Alerts**:
  - Implemented `PrometheusMetrics` in `app/core/metrics.py` and mounted `GET /metrics` (`text/plain; version=0.0.4`).
  - Added non-blocking `WebhookNotifier` (`app/notifications/webhooks.py`) supporting Telegram Bot API, Discord, and Generic JSON webhooks with 5-second timeouts and URL token redaction.
  - Added `GET /api/v1/dashboard/stream` Server-Sent Events (SSE) endpoint with clean disconnect/shutdown handling.
- **Web Dashboard Backtest Lab & Live Stream Upgrade (`app/web/`)**: Added bilingual (`EN | VI`, Dark & Light) **Backtest Lab** tab with parameter controls, 6 KPI cards, HiDPI Canvas **Equity Curve** (`EquityCurveChart`), and Trade History table, plus SSE live status pill (with polling fallback), **Sync Live Prices** button in Paper Mode, and `/favicon.ico` SVG icon route.
- **Production Docker, CI & Community Templates**: Added `migrate` (`alembic upgrade head`) init service to `docker-compose.yml`, extracted local dev `--reload` & volume mounts to `docker-compose.override.yml`, added PostgreSQL 15 `integration-tests` job to `.github/workflows/ci.yml`, added `ADR-006`, and added `.github/` issue/PR templates and Dependabot config.
- **Bilingual `v1.1.0` Documentation & Verified Screenshots**: Synced `README.md` (EN) and `README.vi.md` (VI) to 100% `v1.1.0` parity with updated architecture diagram, CLI backtester commands, expanded API/environment tables, and 6 refreshed screenshots under `docs/screenshots/` (including `backtest-lab-en.png`).

### Security
- **Server-Side Scoped RBAC (`app/api/auth.py`, `app/config/settings.py`)**: Added `TRADER_API_KEY` (`["TRADER"]`) and `RISK_MANAGER_API_KEY` (`["TRADER", "RISK_MANAGER"]`) with strict server-side role derivation so client-supplied `X-Operator-Roles` headers can never escalate privileges when `APP_DEMO_MODE=false`.
- **Non-Demo Startup Secret Validator (`app/config/settings.py`)**: Rejected startup with `ValueError` when `APP_DEMO_MODE=false` or `ENVIRONMENT=production` and `SECRET_KEY` is still a default placeholder or shorter than 32 characters.
- **Upgraded Runtime Dependencies (`pyproject.toml`, `uv.lock`)**: Upgraded 2024 pinned dependencies (`fastapi`, `uvicorn`, `openai`, `httpx`, `pydantic`, `pydantic-settings`, `sqlalchemy[asyncio]`, `alembic`, `asyncpg`, `redis`, `websockets`) to current stable Python 3.12+ releases.

### Fixed
- **OpenAI Structured-Output Client (`app/ai/client.py`)**: Fixed broken `openai` SDK call by removing `# type: ignore[attr-defined]`, migrating to the verified `client.responses.parse(..., instructions=..., input=..., text_format=AIReviewerOutput, store=False)` signature, and enriching prompts with indicator context (`close`, `ema20`, `ema50`, `rsi14`, `atr14`).
- **Foreign Key Propagation (`app/risk/services.py`, `app/risk/schemas.py`)**: Wired persisted `AIReview.id` into `ReviewedSignalContext.reviewed_signal_id` so PostgreSQL `RiskDecision` and `TradeProposal` foreign keys link cleanly.
- **Dashboard Responsive & Chart Polish (`app/web/`, `app/main.py`)**: Wrapped mobile (`390px`) header controls and ticker metadata to eliminate horizontal overflow, aligned edge X-axis timestamps on `EquityCurveChart`, and eliminated `/favicon.ico` 404 console errors.
- **Documentation Hygiene**: Removed duplicate root `PHASE5A_VERIFICATION.md` and `docs/SECURITY.md`, updated `SECURITY.md` for v1.1.0 server-side scoped RBAC, and marked `docs/adr-003-react-vite-spa-instead-of-nextjs.md` as superseded by `ADR-006`.

## [1.0.0] - 2026-12-17

### Added
- **FastAPI Entrypoint (`app/main.py`) and CLI Launcher (`main.py`)**: Wired the REST API server, health checks (`/health`, `/api/v1/health`), OpenAPI docs (`/docs`, `/redoc`), HTTP security headers middleware, and built-in dashboard routes (`/`, `/dashboard`).
- **Zero-Config Paper Simulation Engine (`app/demo/simulator.py`)**: Added deterministic multi-symbol (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`) and multi-timeframe (`15m`, `1h`, `4h`) simulation running the production `IndicatorEngine`, `StrategyEngine`, `RiskEngine`, `CircuitBreaker`, `BinanceRateLimiter`, and `ReconciliationService` without external database or exchange credentials.
- **Dashboard Telemetry and Operator Control API (`app/api/v1/endpoints/dashboard.py`)**: Added read endpoints (`/overview`, `/candles`, `/orders`, `/reviews`, `/risk`) and guarded operator controls (pause/resume, persistent Kill Switch activation and 2-step `I CONFIRM RESET` recovery, proposal approve/reject with fresh Risk Engine re-validation, simulation stepping, reset, and reconciliation).
- **Built-in Bilingual Web Control Dashboard (`app/web/`)**: Added a dark/light monitoring terminal with HiDPI Canvas candlesticks, EMA(20)/EMA(50) and Entry/SL/TP overlays, synchronized RSI(14)/ATR(14) strips, operator approval queue, positions and execution intents blotter, fail-closed AI Trade Reviewer verdicts, risk gauges, and persisted English/Vietnamese (`EN | VI`) language switching.
- **Bilingual Documentation and Verified Screenshots**: Added matched English (`README.md`) and Vietnamese (`README.vi.md`) documentation with architecture diagrams, API/environment tables, financial risk warnings, and desktop/mobile screenshots in `docs/screenshots/`.
- **Open-Source Release Hygiene**: Added MIT `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, GitHub Actions CI workflow (`.github/workflows/ci.yml`), and expanded unit/API test coverage to 232 unit tests.

### Fixed
- Fixed `ApplicationRiskService` drawdown Kill Switch trigger mismatch against `RiskEngine`'s `"Max total drawdown exceeded (Kill Switch)"` reason string.
- Hardened `PreflightValidator` to reject blank `SecretStr` credentials as `MISSING_CREDENTIALS`.
- Switched `app/api/auth.py` API key verification to constant-time `hmac.compare_digest`.
- Aligned `Order.proposal_id` foreign key column type (`UUID(as_uuid=True)`) with `TradeProposal.id`.
- Formatted deterministic strategy rule decimals to 2 places, localized rule reasons and Kill Switch reset defaults in Vietnamese, and polished mobile chrome and accessibility labels.
- Resolved all 70 `ruff` lint issues and 107 strict `mypy` errors across `app/` and `tests/`.
- Removed tracked `.coverage` artifact from Git and tightened `.gitignore`.

[1.2.0]: https://github.com/KinSred/ez-quant/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/KinSred/ez-quant/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/KinSred/ez-quant/releases/tag/v1.0.0
