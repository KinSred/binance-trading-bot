#!/usr/bin/env bash
set -e

echo "Starting Phase 5A Binance Testnet Operational Verification..."

if [ -f ".env.testnet.local" ]; then
    echo "Loading .env.testnet.local..."
    export $(grep -v '^#' .env.testnet.local | xargs)
fi

if [[ -z "${TEST_BINANCE_API_KEY:-}" || -z "${TEST_BINANCE_API_SECRET:-}" ]]; then
    echo "SKIPPED: Binance Spot Testnet credentials are unavailable."
    exit 77
fi

echo "Running Binance Spot Testnet Integration Tests..."
export EXECUTION_MODE="VALIDATION_ONLY"
uv run pytest -m binance_testnet -q -ra

echo "Binance Testnet Verification completed successfully."
exit 0
