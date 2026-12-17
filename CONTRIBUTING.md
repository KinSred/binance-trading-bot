# Contributing to Binance Algorithmic Trading Bot

Thank you for contributing to `binance-trading-bot`. Because this codebase handles market data, risk engines, and exchange execution pipelines, every change must uphold strict safety, determinism, and test coverage standards.

## Development Setup

1. Install [uv](https://docs.astral.sh/uv/) and Python 3.12+.
2. Clone the repository and sync dependencies:
   ```bash
   git clone https://github.com/KinSred/binance-trading-bot.git
   cd binance-trading-bot
   uv sync
   ```
3. Run the zero-config Paper Simulation Mode & Web Control Dashboard locally:
   ```bash
   uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
   Then open `http://127.0.0.1:8000` (Web Dashboard) and `http://127.0.0.1:8000/docs` (OpenAPI).

## Quality Gates (Required Before Pull Request)

Every pull request must pass all automated checks with zero warnings or errors:

```bash
uv run ruff check .
uv run mypy app
uv run pytest tests/unit
```

Or run the combined target:

```bash
make check
```

## Non-Negotiable Safety Boundaries

- **Live trading stays locked off by default**: Never relax `LIVE_TRADING_ENABLED=false`, `HUMAN_APPROVAL_REQUIRED=true`, or Testnet endpoint guards without explicit design review and corresponding unit tests.
- **No secrets in git**: Never commit `.env`, API keys, tokens, or real account dumps. Keep all credential fields wrapped in `SecretStr` with `repr=False` and `exclude=True`.
- **Deterministic decimal math**: Always use Python's `Decimal` for prices, quantities, stop-loss/take-profit levels, and PnL calculations in backend domain engines.
- **Fail-closed AI review**: Any AI Reviewer timeout, schema mismatch, or low-confidence response must default safely to `HOLD` / `ABSTAIN` and can never override the Risk Engine.
- **Bilingual UI parity**: Any label added to the Web Control Dashboard (`app/web/`) must include both English (`en`) and Vietnamese (`vi`) entries in `app/web/static/i18n.js`.

## Pull Request Process

1. Create a focused branch from `main`.
2. Add or update unit tests in `tests/unit/` covering both happy paths and failure/safety paths.
3. Verify `ruff`, `mypy`, and `pytest` pass cleanly.
4. Summarize behavioral changes, risk impact, and verification output in your PR description.
