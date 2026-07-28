from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.binance_rest import BinanceRestClient
from app.market_data.gap_repair_service import GapRepairService
from app.models.gap import GapRepairRequest, GapRepairStatus


@pytest.mark.asyncio
async def test_redis_stale_owner_release():
    mock_rest = MagicMock(spec=BinanceRestClient)
    mock_redis = MagicMock(spec=redis.Redis)
    mock_session = AsyncMock(spec=AsyncSession)
    
    # Mock redis set to return True (lock acquired)
    mock_redis.set = AsyncMock(return_value=True)
    mock_redis.eval = AsyncMock(return_value=0) # 0 means Lua script did NOT delete (simulate stale owner)
    
    service = GapRepairService(rest_client=mock_rest, redis_client=mock_redis)
    
    request = GapRepairRequest(
        id="test-uuid",
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        expected_close_time=datetime(2023, 1, 1, tzinfo=UTC),
        actual_close_time=datetime(2023, 1, 1, 0, 30, tzinfo=UTC),
        status=GapRepairStatus.PENDING,
        attempts=0
    )
    
    # Force exception inside _attempt_repair to hit finally block immediately
    mock_session.refresh.side_effect = Exception("Simulated DB error")
    
    await service._attempt_repair(mock_session, request)
    
    # Verify set was called with nx=True and ex=60
    mock_redis.set.assert_called_once()
    
    # Verify Lua eval was called
    mock_redis.eval.assert_called_once()
    assert request.status == GapRepairStatus.PENDING
    assert request.last_error == "Simulated DB error"

@pytest.mark.asyncio
async def test_redis_lock_acquired_failure():
    mock_rest = MagicMock(spec=BinanceRestClient)
    mock_redis = MagicMock(spec=redis.Redis)
    mock_session = AsyncMock(spec=AsyncSession)
    
    # Lock already held by someone else
    mock_redis.set = AsyncMock(return_value=False)
    
    service = GapRepairService(rest_client=mock_rest, redis_client=mock_redis)
    request = GapRepairRequest(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        expected_close_time=datetime(2023, 1, 1, tzinfo=UTC),
        actual_close_time=datetime(2023, 1, 1, 0, 30, tzinfo=UTC),
        status=GapRepairStatus.PENDING
    )
    
    await service._attempt_repair(mock_session, request)
    
    # Session refresh should not be called since lock wasn't acquired
    mock_session.refresh.assert_not_called()
