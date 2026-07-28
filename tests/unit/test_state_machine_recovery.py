import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from httpx import HTTPStatusError, Request, Response
from app.execution.state_machine import TestOrderStateMachine as StateMachine
from app.models.trading_workflow import ExecutionIntent
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

def create_mock_session_maker(initial_status="READY_FOR_TEST_ORDER"):
    intent = MagicMock(spec=ExecutionIntent)
    intent.id = 1
    intent.status = initial_status
    intent.version = 1
    intent.client_order_id = "agy-test-123"

    class MockSession:
        async def __aenter__(self):
            return self
            
        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass
            
        async def execute(self, stmt):
            class MockResult:
                def scalar_one_or_none(self):
                    return intent
            return MockResult()
            
        async def commit(self):
            pass
            
        def add(self, instance):
            pass
            
    def session_maker():
        return MockSession()
        
    return session_maker

@pytest.fixture
def mock_gateway():
    return AsyncMock()

@pytest.mark.asyncio
async def test_network_timeout_results_in_unknown(mock_gateway):
    mock_session_maker = create_mock_session_maker("READY_FOR_TEST_ORDER")
    mock_gateway.test_new_order.side_effect = Exception("Timeout connecting to Binance")
    
    sm = StateMachine(mock_session_maker, mock_gateway)
    
    status = await sm.process_intent(1, {"symbol": "BTCUSDT", "side": "BUY", "order_type": "LIMIT"})
    assert status == "UNKNOWN"

@pytest.mark.asyncio
async def test_does_not_resubmit_superseded(mock_gateway):
    mock_session_maker = create_mock_session_maker("SUPERSEDED")
    sm = StateMachine(mock_session_maker, mock_gateway)
    status = await sm.process_intent(1, {"symbol": "BTCUSDT", "side": "BUY", "order_type": "LIMIT"})
    
    assert status == "SUPERSEDED"
    mock_gateway.test_new_order.assert_not_called()

@pytest.mark.asyncio
async def test_does_not_resubmit_unknown(mock_gateway):
    mock_session_maker = create_mock_session_maker("UNKNOWN")
    sm = StateMachine(mock_session_maker, mock_gateway)
    status = await sm.process_intent(1, {"symbol": "BTCUSDT", "side": "BUY", "order_type": "LIMIT"})
    
    assert status == "UNKNOWN"
    mock_gateway.test_new_order.assert_not_called()

@pytest.mark.asyncio
async def test_does_not_resubmit_validated(mock_gateway):
    mock_session_maker = create_mock_session_maker("TEST_ORDER_VALIDATED")
    sm = StateMachine(mock_session_maker, mock_gateway)
    status = await sm.process_intent(1, {"symbol": "BTCUSDT", "side": "BUY", "order_type": "LIMIT"})
    
    assert status == "TEST_ORDER_VALIDATED"
    mock_gateway.test_new_order.assert_not_called()
