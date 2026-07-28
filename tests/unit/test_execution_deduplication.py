import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from app.execution.deduplication import DeduplicationService

def test_build_execution_report_key():
    key = DeduplicationService.build_execution_report_key("ACC", "BTCUSDT", "1", "2", "NEW", 12345)
    assert key == "ACC_er_BTCUSDT_1_2_NEW_12345"

def test_build_balance_update_key():
    key = DeduplicationService.build_balance_update_key("ACC", "BTC", 123, 456, "1.0")
    assert key == "ACC_bu_BTC_123_456_1.0"

def test_build_outbound_position_key():
    key = DeduplicationService.build_outbound_position_key("ACC", 123, "hash")
    assert key == "ACC_oap_123_hash"

@pytest.mark.asyncio
async def test_insert_idempotency_key_success():
    session = AsyncMock()
    mock_result = MagicMock()
    mock_result.rowcount = 1
    session.execute.return_value = mock_result
    
    assert await DeduplicationService.insert_idempotency_key(session, "key1") is True

@pytest.mark.asyncio
async def test_insert_idempotency_key_duplicate():
    session = AsyncMock()
    mock_result = MagicMock()
    mock_result.rowcount = 0
    session.execute.return_value = mock_result
    
    assert await DeduplicationService.insert_idempotency_key(session, "key1") is False
