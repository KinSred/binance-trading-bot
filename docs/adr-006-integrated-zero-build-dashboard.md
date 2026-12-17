# ADR 006: Integrated Zero-Build Web Control Dashboard in FastAPI

## Status
Accepted (Supersedes [ADR-003](adr-003-react-vite-spa-instead-of-nextjs.md))

## Context
The trading bot requires an internal control, risk monitoring, approval queue, and historical backtesting terminal for both zero-config local Paper Simulation Mode (`APP_DEMO_MODE=true`) and PostgreSQL-backed deployments (`APP_DEMO_MODE=false`). Maintaining a separate React/Vite SPA plus an Nginx container introduced Node.js toolchain friction, extra build steps, and multi-origin CORS/auth configuration overhead for Python-first quant engineers and open-source adopters.

## Decision
Serve the bilingual (`EN | VI`) Web Control Dashboard directly from FastAPI (`app/web/index.html` and `app/web/static/{styles.css,i18n.js,chart.js,app.js}`):
- **Zero-build static assets**: Pure standards-based HTML, CSS custom properties (Dark & Light themes with Windows-safe Vietnamese typography), vanilla ES modules/IIFE scripts, and HiDPI `<canvas>` charts (`TerminalChart` for candlesticks/EMA/RSI/ATR and `EquityCurveChart` for Backtest Lab).
- **Same-origin API & SSE streaming**: Consumes `/api/v1/dashboard/*` and Server-Sent Events (`/api/v1/dashboard/stream`) directly on the FastAPI origin with graceful polling fallback.
- **Unified backend**: Reads and mutates through `TradingControlBackend` (`DemoControlBackend` or `PostgresControlBackend`) without duplicating business logic in frontend JavaScript.

## Consequences
- **Positive**: One-command startup (`uv run python main.py --demo`) with zero Node.js dependency, instant cold start, unified security headers middleware, and simple Docker packaging.
- **Negative**: Complex client-side state graphs require deliberate DOM structuring and modular vanilla JS organization rather than a component framework.
