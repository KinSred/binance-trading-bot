import pytest
from pydantic import ValidationError

from app.config.settings import Settings


def test_default_execution_mode():
    settings = Settings(environment="development")
    assert settings.execution_mode == "DISABLED"
    assert settings.live_trading_enabled is False

def test_production_is_rejected():
    with pytest.raises(ValidationError, match="PRODUCTION execution mode is not permitted in Phase 5A"):
        Settings(environment="development", execution_mode="PRODUCTION")

def test_testnet_execution_is_rejected():
    with pytest.raises(ValidationError, match="TESTNET_EXECUTION execution mode is not permitted in Phase 5A"):
        Settings(environment="development", execution_mode="TESTNET_EXECUTION")

def test_live_trading_is_rejected():
    with pytest.raises(ValidationError, match="live_trading_enabled must be false in Phase 5A"):
        Settings(environment="development", live_trading_enabled=True)

def test_production_endpoints_rejected():
    with pytest.raises(ValidationError, match="Invalid REST endpoint for Phase 5A"):
        Settings(environment="development", binance_rest_base_url="https://api.binance.com")
        
    with pytest.raises(ValidationError, match="Invalid WS Stream endpoint for Phase 5A"):
        Settings(environment="development", binance_ws_stream_base_url="wss://stream.binance.com:9443/ws")

def test_http_rejected():
    with pytest.raises(ValidationError, match="Invalid REST endpoint for Phase 5A"):
        Settings(environment="development", binance_rest_base_url="http://testnet.binance.vision")

def test_ws_rejected():
    with pytest.raises(ValidationError, match="Invalid WS Stream endpoint for Phase 5A"):
        Settings(environment="development", binance_ws_stream_base_url="wss://testnet.binance.vision/ws")

def test_user_info_url_rejected():
    with pytest.raises(ValidationError, match="Invalid REST endpoint for Phase 5A"):
        Settings(environment="development", binance_rest_base_url="https://user:pass@testnet.binance.vision")
