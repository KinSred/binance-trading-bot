import asyncio
import json
import uuid
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

import websockets
from websockets.exceptions import ConnectionClosed

from app.execution.user_data_stream_client import UserDataSubscriptionManager, AuthStrategy

@pytest.fixture
def manager():
    handler = MagicMock()
    m = UserDataSubscriptionManager(handler)
    return m

def test_api_key_and_secret_redacted_from_repr(manager):
    rep = repr(manager)
    assert "api_key" not in rep
    assert "api_secret" not in rep
    assert "signature" not in rep

@pytest.mark.asyncio
async def test_authentication_request_format(manager):
    manager.ws = AsyncMock()
    req_id = await manager._send_subscription_request()
    
    assert manager.ws.send.called
    call_arg = manager.ws.send.call_args[0][0]
    req = json.loads(call_arg)
    
    assert req["id"] == req_id
    assert req["method"] == "userDataStream.subscribe.signature"
    assert "apiKey" in req["params"]
    assert "signature" in req["params"]
    assert "timestamp" in req["params"]

@pytest.mark.asyncio
async def test_auth_strategy_rejection(manager):
    manager.ws = AsyncMock()
    manager.auth_strategy = AuthStrategy.ED25519_SESSION_AUTH
    with pytest.raises(NotImplementedError):
        await manager._send_subscription_request()

@pytest.mark.asyncio
async def test_send_app_ping(manager):
    manager.ws = AsyncMock()
    req_id = await manager._send_app_ping()
    assert manager.ws.send.called
    req = json.loads(manager.ws.send.call_args[0][0])
    assert req["method"] == "ping"

@pytest.mark.asyncio
async def test_handle_messages_subscription_response(manager):
    manager.ws = AsyncMock()
    manager.ws.__aiter__.return_value = [json.dumps({"id": "some_id", "result": {"listenKey": "test_listen_key"}})]
    
    await manager._handle_messages()
    
    assert manager.subscription_id == "test_listen_key"
    assert manager.is_ready is True
    manager.message_handler.assert_called_once()

@pytest.mark.asyncio
async def test_handle_messages_event_dispatch(manager):
    manager.ws = AsyncMock()
    manager.ws.__aiter__.return_value = [json.dumps({"e": "executionReport", "s": "BTCUSDT"})]
    
    await manager._handle_messages()
    manager.message_handler.assert_called_once()

@pytest.mark.asyncio
async def test_handle_messages_invalid_json(manager):
    manager.ws = AsyncMock()
    manager.ws.__aiter__.return_value = ["not json", json.dumps({"e": "outboundAccountPosition"})]
    
    await manager._handle_messages()
    assert manager.message_handler.call_count == 1

@pytest.mark.asyncio
async def test_handle_messages_connection_closed(manager):
    manager.ws = AsyncMock()
    
    class RaisingIter:
        def __aiter__(self):
            return self
        async def __anext__(self):
            raise ConnectionClosed(None, None)
            
    manager.ws.__aiter__.side_effect = lambda: RaisingIter()
    
    # Should not raise
    await manager._handle_messages()

@pytest.mark.asyncio
async def test_stop_graceful_unsubscribe(manager):
    manager.running = True
    manager.is_ready = True
    manager.ws = AsyncMock()
    manager.subscription_id = "test_listen_key"
    
    await manager.stop()
    
    assert manager.running is False
    assert manager.is_ready is False
    manager.ws.send.assert_called_once()
    req = json.loads(manager.ws.send.call_args[0][0])
    assert req["method"] == "userDataStream.stop"
    assert req["params"]["listenKey"] == "test_listen_key"
    manager.ws.close.assert_called_once()

@pytest.mark.asyncio
async def test_stop_graceful_unsubscribe_no_sub_id(manager):
    manager.running = True
    manager.ws = AsyncMock()
    manager.subscription_id = None
    
    await manager.stop()
    assert not manager.ws.send.called
    manager.ws.close.assert_called_once()

@pytest.mark.asyncio
async def test_connection_loop_break_on_not_running(manager):
    # Test that loop immediately exits if running is False
    manager.running = False
    await manager._connection_loop() # Should exit immediately without connecting

@pytest.mark.asyncio
async def test_connection_loop_reconnects_on_exception(manager):
    # Mock websockets.connect to raise an exception, then we stop running to break the loop
    manager.running = True
    
    def side_effect(*args, **kwargs):
        manager.running = False # Break loop after first exception
        raise ValueError("Network error")
        
    with patch("websockets.connect", new_callable=MagicMock) as mock_connect:
        mock_connect.side_effect = side_effect
        await manager._connection_loop()
        
    assert manager.is_ready is False

@pytest.mark.asyncio
async def test_start_creates_task(manager):
    manager.start()
    assert manager.running is True
    assert manager._loop_task is not None
    await manager.stop()

@pytest.mark.asyncio
async def test_duplicate_reconnect_protection(manager):
    manager.running = True
    manager.start() # Should not create a new task if already running
    assert manager._loop_task is None
@pytest.mark.asyncio
async def test_send_app_ping_not_connected(manager):
    with pytest.raises(RuntimeError, match="WebSocket not connected"):
        await manager._send_app_ping()

@pytest.mark.asyncio
async def test_send_subscription_request_not_connected(manager):
    with pytest.raises(RuntimeError, match="WebSocket not connected"):
        await manager._send_subscription_request()
        
@pytest.mark.asyncio
async def test_stop_cancelled_error(manager):
    manager.running = True
    manager._loop_task = asyncio.create_task(asyncio.sleep(10))
    manager._loop_task.cancel()
    # Should not raise
    await manager.stop()
    
@pytest.mark.asyncio
async def test_stop_send_exception(manager):
    manager.running = True
    manager.is_ready = True
    manager.ws = AsyncMock()
    manager.subscription_id = "test_listen_key"
    manager.ws.send.side_effect = Exception("error")
    # Should ignore exception during graceful stop
    await manager.stop()
    manager.ws.close.assert_called_once()

@pytest.mark.asyncio
async def test_handle_messages_result_without_listen_key(manager):
    manager.ws = AsyncMock()
    # Provide a result that doesn't have listenKey
    manager.ws.__aiter__.return_value = [json.dumps({"id": "some_id", "result": {"other": "value"}})]
    
    await manager._handle_messages()
    assert manager.subscription_id is None
    manager.message_handler.assert_called_once()

@pytest.mark.asyncio
async def test_connection_loop_success_branch(manager):
    manager.running = True
    
    # We will mock _handle_messages to yield back to event loop, then break.
    
    class MockWSContextManager:
        async def __aenter__(self):
            return AsyncMock()
        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass

    async def mock_handle_messages(*args, **kwargs):
        manager.is_ready = True
        await asyncio.sleep(0.01) # give heartbeat a chance to run
        manager.running = False

    real_sleep = asyncio.sleep
    async def fast_sleep(x, *args, **kwargs):
        if x == 60:
            await real_sleep(0)
        else:
            await real_sleep(x)

    with patch("websockets.connect", return_value=MockWSContextManager()), \
         patch.object(manager, "_send_subscription_request", new_callable=AsyncMock), \
         patch.object(manager, "_send_app_ping", new_callable=AsyncMock) as mock_ping, \
         patch("asyncio.sleep", side_effect=fast_sleep), \
         patch.object(manager, "_handle_messages", side_effect=mock_handle_messages):
        
        await manager._connection_loop()
        assert manager.is_ready is False
        mock_ping.assert_called()

@pytest.mark.asyncio
async def test_connection_loop_reconnect_delay(manager):
    # Test that reconnect_delay doubles up to 60s
    manager.running = True
    manager.reconnect_delay = 40.0
    
    call_count = 0
    def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count >= 2:
            manager.running = False
        raise ValueError("Network error")
        
    with patch("websockets.connect", new_callable=MagicMock) as mock_connect, \
         patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        mock_connect.side_effect = side_effect
        await manager._connection_loop()
        
        # After first failure, it should sleep for 40.0, then delay becomes min(80, 60)=60.0
        # Then it calls connect again, which raises exception, sets running=False, and breaks BEFORE sleeping again.
        assert mock_sleep.call_count == 1
        mock_sleep.assert_any_call(40.0)
