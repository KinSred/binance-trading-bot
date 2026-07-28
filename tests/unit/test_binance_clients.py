from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.market_data.binance_rest import (
    BinanceRestClient,
    BinanceRestError,
)
from app.market_data.binance_ws import BinanceWebSocketManager


@pytest.mark.asyncio
async def test_rest_client_success():
    client = BinanceRestClient(max_retries=1)
    
    with patch("httpx.AsyncClient.request", new_callable=AsyncMock) as mock_request:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"serverTime": 12345}
        mock_request.return_value = mock_response
        
        server_time = await client.get_server_time()
        assert server_time == 12345

@pytest.mark.asyncio
async def test_rest_client_rate_limit():
    client = BinanceRestClient(max_retries=1, backoff_initial=0)
    
    with patch("httpx.AsyncClient.request", new_callable=AsyncMock) as mock_request:
        mock_response = AsyncMock()
        mock_response.status_code = 429
        mock_request.return_value = mock_response
        
        with pytest.raises(BinanceRestError, match="Max retries reached"):
            await client.get_server_time()
            
        assert mock_request.call_count == 2

@pytest.mark.asyncio
async def test_ws_manager_build_url():
    async def dummy_handler(msg): pass
    
    manager = BinanceWebSocketManager(
        base_url="wss://stream.testnet.binance.vision/ws",
        symbols=["BTCUSDT", "ETHUSDT"],
        timeframes=["15m", "1h"],
        message_handler=dummy_handler
    )
    
    url = manager._build_stream_url()
    assert "streams=btcusdt@kline_15m/btcusdt@kline_1h/ethusdt@kline_15m/ethusdt@kline_1h" in url

@pytest.mark.asyncio
async def test_ws_manager_lifecycle():
    handled_messages = []
    
    async def handler(msg):
        handled_messages.append(msg)
        
    manager = BinanceWebSocketManager(
        base_url="wss://stream.testnet.binance.vision/ws",
        symbols=["BTCUSDT"],
        timeframes=["15m"],
        message_handler=handler
    )
    
    # We won't actually connect, we will just test close toggle
    assert manager.is_running is False
    await manager.close()
    assert manager.is_running is False
