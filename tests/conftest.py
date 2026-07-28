
# We check if postgres is available before running integration tests
# For this we can just define a marker.
def pytest_configure(config):
    config.addinivalue_line("markers", "postgres_integration: mark test to require real PostgreSQL database")
    config.addinivalue_line("markers", "binance_testnet: mark test to require real Binance testnet credentials")

# We don't implement the actual skip logic here because it requires connecting to the DB
# We'll put it in the test files or as an autouse fixture if marked.
