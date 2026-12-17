# Changelog

All notable changes to `binance-trading-bot` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-17

### Added
- **FastAPI Entrypoint (`app/main.py`) & CLI Launcher (`main.py`)**: Wired full REST API server, health checks (`/health`, `/api/v1/health`), OpenAPI docs (`/docs`), security headers middleware, and static dashboard serving.
- **Zero-Config Paper Simulation Engine (`app/demo/simulator.py`)**: Deterministic multi-symbol (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`) and multi-timeframe (`15m`, `1h`, `4h`) simulation executing the real `IndicatorEngine`, `StrategyEngine`, `RiskEngine`, `CircuitBreaker`, `BinanceRateLimiter`, and `ReconciliationService` with zero external infrastructure required.
- **Dashboard Control & Telemetry API (`app/api/v1/endpoints/dashboard.py`)**: Added read endpoints (`/overview`, `/candles`, `/orders`, `/reviews`, `/risk`) and guarded operator controls (pause/resume, persistent kill-switch activate & 2-step reset, proposal approve/reject with fresh risk re-validation, market tick stepping, reset, and reconciliation).
- **Built-in Institutional Web Control Dashboard (`app/web/`)**: Responsive dark/light monitoring terminal with interactive HiDPI Canvas candlesticks, EMA(20)/EMA(50) overlays, synchronized RSI(14)/ATR(14) oscillator strip, position & execution intent blotter, AI reviewer verdicts, risk gauges, kill-switch confirmation modal, and instant **English / Vietnamese (`EN | VI`)** language switching.
- **Open-Source Release Hygiene**: Added MIT `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, GitHub Actions CI workflow (`.github/workflows/ci.yml`), and comprehensive unit/API test suites.

### Fixed
- Fixed `ApplicationRiskService` drawdown kill-switch trigger mismatch against `RiskEngine`'s `"Max total drawdown exceeded (Kill Switch)"` reason.
- Hardened `PreflightValidator` to reject blank `SecretStr` credentials as `MISSING_CREDENTIALS`.
- Hardened `app/api/auth.py` to use constant-time `hmac.compare_digest` for API key verification.
- Fixed `Order.proposal_id` foreign key column type (`UUID(as_uuid=True)`) to match `TradeProposal.id`.
- Resolved all 70 `ruff` lint issues and 107 strict `mypy` type errors across `app/` and `tests/`.
- Removed tracked `.coverage` artifact from git and hardened `.gitignore`.
