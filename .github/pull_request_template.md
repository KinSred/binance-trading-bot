## Summary
Briefly describe the changes introduced by this pull request.

## Safety & Governance Checklist
- [ ] Phase 5A execution safety guards preserved (`LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`, `HUMAN_APPROVAL_REQUIRED=true`, Testnet-only endpoints).
- [ ] Static order-routing capability test (`tests/unit/test_static_capability.py`) passes.
- [ ] No API keys, secrets, or tokens committed or logged unredacted.
- [ ] Server-side RBAC boundaries preserved (`X-Operator-Roles` cannot escalate privileges when `APP_DEMO_MODE=false`).

## Verification
- [ ] `uv lock --check`
- [ ] `uv run ruff check .`
- [ ] `uv run mypy app`
- [ ] `uv run pytest tests/unit -ra`
- [ ] (If DB/migration changes) `uv run pytest tests/integration -ra -k "not binance_testnet"`
