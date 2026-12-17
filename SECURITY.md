# Security & Financial Safety Policy

Financial safety, credential isolation, and deterministic risk enforcement are first-order invariants of `binance-trading-bot`.

## 1. Safe-by-Default Execution Posture

- **Zero-config Paper Simulation Mode**: By default (`APP_DEMO_MODE=true`), the API and Web Control Dashboard operate purely in local Paper Simulation Mode using deterministic simulated candles and an in-memory ledger. Zero live exchange orders are transmitted.
- **Live Trading Hard-Locked Off**: `LIVE_TRADING_ENABLED=false` and `EXECUTION_MODE=DISABLED` are enforced at startup in `app/config/settings.py`. Real matching-engine endpoints (`POST /api/v3/order`, `DELETE /api/v3/order`) are statically forbidden in `app/execution/gateway.py` and verified by `tests/unit/test_static_capability.py`.
- **Human-in-the-Loop Gate**: `HUMAN_APPROVAL_REQUIRED=true` by default. Trade proposals require explicit operator approval and fresh Risk Engine re-validation before an execution intent is created.
- **Persistent Kill Switch**: Breaching `max_total_drawdown_pct` or triggering the emergency stop engages a persistent Kill Switch that blocks all new approvals and execution intents until manually reset with the explicit confirmation phrase `I CONFIRM RESET`.

## 2. API Key & Secret Hygiene

- **Never commit secrets**: `.env`, `.env.local`, and `.env.*.local` are excluded via `.gitignore`. Keep `.env.example` strictly populated with placeholders.
- **No withdrawal permissions**: Never enable withdrawal or margin/futures permissions on any Binance API key used with this software.
- **Separate credentials**: Use dedicated Binance Spot Testnet keys for validation workflows; never reuse production keys in development or staging.
- **Secret redaction**: `binance_api_key`, `binance_api_secret`, `openai_api_key`, `postgres_password`, `secret_key`, `trader_api_key`, `risk_manager_api_key`, `webhook_url`, `discord_webhook_url`, and `telegram_bot_token` are configured with `repr=False` and `exclude=True` in `Settings`, verified by `tests/unit/test_secret_redaction.py`.
- **Server-side scoped RBAC & startup secret guard**: When `APP_DEMO_MODE=false` (or `ENVIRONMENT=production`), startup fails fast (`ValueError`) if `SECRET_KEY` is a default placeholder or shorter than 32 characters. Operator authentication (`app/api/auth.py`) performs constant-time `hmac.compare_digest` verification against server-side scoped keys (`TRADER_API_KEY` grants `["TRADER"]`; `RISK_MANAGER_API_KEY` grants `["TRADER", "RISK_MANAGER"]`, with least-privilege `SECRET_KEY` fallback granting only `["TRADER"]` when scoped keys are unset) plus `X-Operator-Id`. Client-supplied `X-Operator-Roles` headers can **never** escalate privileges when `APP_DEMO_MODE=false`.

## 3. AI Reviewer Isolation

- The AI Trade Reviewer (`app/ai/`) never receives Binance API credentials and cannot call the exchange gateway or modify Risk Engine sizing/limits.
- Any OpenAI timeout, network exception, invalid structured payload, or confidence score below `ai_minimum_confidence` fails closed (`ABSTAIN` / `FAILED_CLOSED` -> `HOLD`).

## 4. Network & Deployment Hardening

- Bind locally (`127.0.0.1`) during development.
- In production or shared environments, terminate TLS behind a reverse proxy (Nginx, Cloudflare, ALB), set a strong randomly generated `SECRET_KEY`, restrict IP allowlists on Binance API keys, and set `APP_DEMO_MODE=false`.

## 5. Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities, credential leaks, or risk-bypass bugs.

Report privately via [GitHub Security Advisories](https://github.com/KinSred/binance-trading-bot/security/advisories/new) with:
- Affected component and version
- Reproduction steps or proof of concept
- Potential security or financial impact

We aim to acknowledge security reports promptly and coordinate a fix before public disclosure.

## 6. Financial Risk Disclaimer

This software is provided under the MIT License without warranty of any kind. Cryptocurrency trading involves high risk of capital loss. Operators are solely responsible for validating configurations, exchange rules, and risk limits before connecting any external exchange credentials.
