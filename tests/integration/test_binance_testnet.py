import os

import pytest


@pytest.mark.binance_testnet
@pytest.mark.skipif(not os.environ.get("TEST_BINANCE_API_KEY"), reason="No Binance Testnet credentials")
def test_user_data_stream_subscription():
    pass

@pytest.mark.binance_testnet
@pytest.mark.skipif(not os.environ.get("TEST_BINANCE_API_KEY"), reason="No Binance Testnet credentials")
def test_reconnect_resubscribe():
    pass

@pytest.mark.binance_testnet
@pytest.mark.skipif(not os.environ.get("TEST_BINANCE_API_KEY"), reason="No Binance Testnet credentials")
def test_secret_redaction():
    pass
