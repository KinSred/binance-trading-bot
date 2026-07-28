#!/usr/bin/env bash
set -e

echo "Starting Phase 5A PostgreSQL Operational Verification..."

export PHASE5A_PG_PORT=${PHASE5A_PG_PORT:-5433}
export TEST_DATABASE_URL="postgresql+asyncpg://test_user:test_pass@127.0.0.1:${PHASE5A_PG_PORT}/test_db"
export EXECUTION_MODE="VALIDATION_ONLY"
export ENVIRONMENT="test"

function cleanup {
    echo "Tearing down PostgreSQL test environment..."
    docker compose -f docker-compose.test.yml down || true
}

echo "Starting PostgreSQL test environment..."
if ! docker compose -f docker-compose.test.yml up -d postgres-test; then
    echo "SKIPPED: PostgreSQL database is not available."
    exit 77
else
    trap cleanup EXIT
    
    echo "Waiting for PostgreSQL to be ready..."
    # Wait for the healthcheck
    for i in {1..15}; do
        if docker compose -f docker-compose.test.yml ps | grep -q "healthy"; then
            echo "PostgreSQL is healthy!"
            break
        fi
        sleep 1
    done

    # Guard checks (only if we have the DB)
    if [[ "$TEST_DATABASE_URL" != *"/test_db"* ]]; then
        echo "ERROR: Database name must be test_db"
        exit 1
    fi

    if [[ "$TEST_DATABASE_URL" != *"127.0.0.1"* && "$TEST_DATABASE_URL" != *"localhost"* ]]; then
        echo "ERROR: Host must be localhost/127.0.0.1"
        exit 1
    fi

    if [[ "$ENVIRONMENT" != "test" ]]; then
        echo "ERROR: Environment must be test"
        exit 1
    fi

    echo "Verifying Alembic Upgrade..."
    uv run alembic upgrade head

    echo "Verifying Alembic Check..."
    uv run alembic check
fi

echo "Running PostgreSQL Integration Tests..."
uv run pytest -m postgres_integration -q -ra

echo "PostgreSQL Verification completed successfully."
exit 0
