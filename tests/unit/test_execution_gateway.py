import pytest
from unittest.mock import AsyncMock, patch, MagicMock
import httpx
from pydantic import SecretStr
from app.execution.gateway import BinanceSpotGateway

@pytest.fixture
def gateway():
    return BinanceSpotGateway(SecretStr("key"), SecretStr("sec"))

@pytest.mark.asyncio
async def test_ping_success(gateway):
    gateway.client = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    gateway.client.get.return_value = mock_resp
    
    assert await gateway.ping() is True

@pytest.mark.asyncio
async def test_ping_fail(gateway):
    gateway.client = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = httpx.HTTPError("error")
    gateway.client.get.return_value = mock_resp
    
    assert await gateway.ping() is False

@pytest.mark.asyncio
async def test_get_server_time(gateway):
    gateway.client = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"serverTime": 123456789}
    gateway.client.get.return_value = mock_resp
    
    res = await gateway.get_server_time()
    assert res == 123456789

@pytest.mark.asyncio
async def test_get_exchange_info_with_symbol(gateway):
    gateway.client = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"symbols": []}
    gateway.client.get.return_value = mock_resp
    
    res = await gateway.get_exchange_info("BTCUSDT")
    gateway.client.get.assert_called_with("/api/v3/exchangeInfo", params={"symbol": "BTCUSDT"})

@pytest.mark.asyncio
async def test_signed_request_methods(gateway):
    gateway.client = AsyncMock()
    gateway.clock = MagicMock()
    gateway.clock.is_stale.return_value = False
    gateway.clock.get_server_time_ms.return_value = 1000
    
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"data": "test"}
    gateway.client.get.return_value = mock_resp
    gateway.client.post.return_value = mock_resp
    gateway.client.delete.return_value = mock_resp
    
    res = await gateway._signed_request("GET", "/test", {})
    assert res == {"data": "test"}
    
    res2 = await gateway._signed_request("POST", "/test", {})
    assert res2 == {"data": "test"}
    
    res3 = await gateway._signed_request("DELETE", "/test", {})
    assert res3 == {"data": "test"}
    
    with pytest.raises(ValueError, match="Unsupported method: PUT"):
        await gateway._signed_request("PUT", "/test", {})
        
@pytest.mark.asyncio
async def test_signed_request_failure(gateway):
    gateway.client = AsyncMock()
    gateway.clock = MagicMock()
    gateway.clock.is_stale.return_value = False
    gateway.clock.get_server_time_ms.return_value = 1000
    
    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = httpx.HTTPError("error")
    gateway.client.get.return_value = mock_resp
    
    with pytest.raises(httpx.HTTPError):
        await gateway._signed_request("GET", "/test", {})

@pytest.mark.asyncio
async def test_api_calls(gateway):
    gateway._signed_request = AsyncMock(return_value={"test": "data"})
    
    await gateway.get_account()
    gateway._signed_request.assert_called_with("GET", "/api/v3/account", {})
    
    await gateway.get_open_orders("BTCUSDT")
    gateway._signed_request.assert_called_with("GET", "/api/v3/openOrders", {"symbol": "BTCUSDT"})
    
    await gateway.get_order("BTCUSDT", 123)
    gateway._signed_request.assert_called_with("GET", "/api/v3/order", {"symbol": "BTCUSDT", "orderId": 123})
    
    await gateway.get_order("BTCUSDT", orig_client_order_id="c1")
    gateway._signed_request.assert_called_with("GET", "/api/v3/order", {"symbol": "BTCUSDT", "origClientOrderId": "c1"})
    
    await gateway.get_my_trades("BTCUSDT")
    gateway._signed_request.assert_called_with("GET", "/api/v3/myTrades", {"symbol": "BTCUSDT", "limit": 500})
    
    await gateway.test_new_order({"symbol": "BTCUSDT"})
    gateway._signed_request.assert_called_with("POST", "/api/v3/order/test", {"symbol": "BTCUSDT"})

@pytest.mark.asyncio
async def test_gateway_close(gateway):
    gateway.client = AsyncMock()
    await gateway.close()
    gateway.client.aclose.assert_called_once()
