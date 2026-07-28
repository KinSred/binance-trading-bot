# Phase 5A Operational Verification

## Overview
This document outlines the strict operational verification steps required before the Phase 5A Quality Gate can be considered fully closed.
The current status of Phase 5A is: **Implementation complete; operational verification pending.**

## Execution Scripts
There are two integration test suites that MUST pass in a real environment before advancing to Phase 5B. 

### 1. PostgreSQL Operational Verification
Run `scripts/verify_phase5a_postgres.sh` with a valid `TEST_DATABASE_URL` pointing to a local PostgreSQL instance.

This suite verifies:
- Alembic upgrade/downgrade consistency.
- `ON CONFLICT DO NOTHING` atomic deduplication behaviour for WebSocket user data streams.
- The `Two-transaction external-call state pattern` using `SELECT FOR UPDATE` locks.
- Concurrency protections for Intent versions and superseding mechanisms.

### 2. Binance Testnet Operational Verification
Run `scripts/verify_phase5a_testnet.sh` with valid `TEST_BINANCE_API_KEY` and `TEST_BINANCE_API_SECRET`.

This suite verifies:
- HMAC subscription signature against Binance Testnet WSS.
- Exact testnet REST endpoint validations.
- Verification that `live_trading_enabled` is explicitly False and that test orders can be processed.
- No `create_order` mutation occurs on the exchange when calling `/api/v3/order/test`.

## Completion Criteria
Only when both of these integration verification scripts pass with a 0 exit code alongside our 90%+ Unit Test Coverage criteria can we officially transition to Phase 5B.
