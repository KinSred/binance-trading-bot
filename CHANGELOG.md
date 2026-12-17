# Changelog

All notable changes to `binance-trading-bot` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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

[1.0.0]: https://github.com/KinSred/binance-trading-bot/releases/tag/v1.0.0
