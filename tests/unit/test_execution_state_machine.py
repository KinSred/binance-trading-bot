from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import HTTPStatusError, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.execution.gateway import BinanceSpotGateway
from app.execution.state_machine import TestOrderStateMachine as StateMachine
from app.models.trading_workflow import ExecutionIntent


@pytest.fixture
def mock_session_maker():
    # Session maker should yield an async context manager that returns a mock session
    class AsyncContextManagerMock:
        def __init__(self, session):
            self.session = session
        async def __aenter__(self):
            return self.session
        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass
            
    mock_session = AsyncMock(spec=AsyncSession)
    
    def maker():
        return AsyncContextManagerMock(mock_session)
        
    maker.mock_session = mock_session
    return maker

@pytest.fixture
def mock_gateway():
    return AsyncMock(spec=BinanceSpotGateway)

@pytest.mark.asyncio
async def test_process_intent_success(mock_session_maker, mock_gateway):
    machine = StateMachine(mock_session_maker, mock_gateway)
    
    intent = ExecutionIntent(
        id="test-id",
        status="READY_FOR_TEST_ORDER",
        execution_mode="VALIDATION_ONLY",
        client_order_id="client123",
        version=1
    )
    
    mock_session = mock_session_maker.mock_session
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = intent
    mock_session.execute.return_value = mock_result
    
    mock_gateway.test_new_order.return_value = {}
    
    proposal_details = {
        "symbol": "BTCUSDT",
        "side": "BUY",
        "order_type": "LIMIT",
        "quantity": Decimal("1.5"),
        "entry_price": Decimal("50000.0")
    }
    
    status = await machine.process_intent("test-id", proposal_details)
    
    assert status == "TEST_ORDER_VALIDATED"
    assert intent.status == "TEST_ORDER_VALIDATED"
    
    assert mock_session.commit.call_count == 2
    mock_gateway.test_new_order.assert_called_once()
    
    params = mock_gateway.test_new_order.call_args[0][0]
    assert params["symbol"] == "BTCUSDT"
    assert params["newClientOrderId"] == "client123"

@pytest.mark.asyncio
async def test_process_intent_wrong_state(mock_session_maker, mock_gateway):
    machine = StateMachine(mock_session_maker, mock_gateway)
    
    intent = ExecutionIntent(
        id="test-id",
        status="CREATED", # Should be READY_FOR_TEST_ORDER
        execution_mode="VALIDATION_ONLY",
        client_order_id="client123"
    )
    
    mock_session = mock_session_maker.mock_session
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = intent
    mock_session.execute.return_value = mock_result
    
    status = await machine.process_intent("test-id", {})
    
    assert status == "CREATED"
    mock_gateway.test_new_order.assert_not_called()

@pytest.mark.asyncio
async def test_process_intent_exchange_error(mock_session_maker, mock_gateway):
    machine = StateMachine(mock_session_maker, mock_gateway)
    
    intent = ExecutionIntent(
        id="test-id",
        status="READY_FOR_TEST_ORDER",
        execution_mode="VALIDATION_ONLY",
        client_order_id="client123",
        version=1
    )
    
    mock_session = mock_session_maker.mock_session
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = intent
    mock_session.execute.return_value = mock_result
    
    # Simulate an HTTP Error from httpx
    err_resp = Response(400, json={"msg": "Exchange rejected order"})
    err_req = Request("POST", "http://test")
    mock_gateway.test_new_order.side_effect = HTTPStatusError("Error", request=err_req, response=err_resp)
    
    status = await machine.process_intent("test-id", {"symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET"})
    
    assert status == "TEST_ORDER_REJECTED"
    assert intent.status == "TEST_ORDER_REJECTED"
    assert intent.last_error == "Exchange rejected order"

@pytest.mark.asyncio
async def test_process_intent_timeout_error(mock_session_maker, mock_gateway):
    machine = StateMachine(mock_session_maker, mock_gateway)
    
    intent = ExecutionIntent(
        id="test-id",
        status="READY_FOR_TEST_ORDER",
        execution_mode="VALIDATION_ONLY",
        client_order_id="client123",
        version=1
    )
    
    mock_session = mock_session_maker.mock_session
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = intent
    mock_session.execute.return_value = mock_result
    
    mock_gateway.test_new_order.side_effect = Exception("Timeout reading from socket")
    
    status = await machine.process_intent("test-id", {"symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET"})
    
    assert status == "UNKNOWN"
    assert intent.status == "UNKNOWN"
    assert "Timeout" in intent.last_error

@pytest.mark.asyncio
async def test_process_intent_not_found(mock_session_maker, mock_gateway):
    class EmptyResult:
        def scalar_one_or_none(self):
            return None
    
    class EmptySession:
        async def __aenter__(self):
            return self
        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass
        async def execute(self, stmt):
            return EmptyResult()
        async def commit(self):
            pass
            
    def empty_session_maker():
        return EmptySession()

    machine = StateMachine(empty_session_maker, mock_gateway)
    with pytest.raises(ValueError, match="ExecutionIntent 999 not found"):
        await machine.process_intent(999, {})

@pytest.mark.asyncio
async def test_process_intent_stop_loss(mock_session_maker, mock_gateway):
    machine = StateMachine(mock_session_maker, mock_gateway)
    intent = ExecutionIntent(
        id="test-id",
        status="READY_FOR_TEST_ORDER",
        version=1,
        client_order_id="c1"
    )
    
    # We override the first transaction to return the intent, and the second transaction to also return it (already modified to SUBMITTING)
    class MultiResult:
        def scalar_one_or_none(self):
            return intent
            
    class MultiSession:
        async def __aenter__(self): return self
        async def __aexit__(self, exc_type, exc_val, exc_tb): pass
        async def execute(self, stmt): return MultiResult()
        async def commit(self): pass
        def add(self, instance): pass

    def multi_session_maker():
        return MultiSession()
        
    machine.session_maker = multi_session_maker
    await machine.process_intent("test-id", {"symbol": "BTCUSDT", "side": "BUY", "order_type": "STOP_LOSS", "stop_loss_price": 50000.5})
    mock_gateway.test_new_order.assert_called_once()
    called_args = mock_gateway.test_new_order.call_args[0][0]
    assert called_args["stopPrice"] == "50000.5"

@pytest.mark.asyncio
async def test_process_intent_reject_json_error(mock_session_maker, mock_gateway):
    from httpx import HTTPStatusError, Request, Response
    
    machine = StateMachine(mock_session_maker, mock_gateway)
    intent = ExecutionIntent(
        id="test-id",
        status="READY_FOR_TEST_ORDER",
        version=1,
        client_order_id="c1"
    )
    
    class MultiResult:
        def scalar_one_or_none(self): return intent
    class MultiSession:
        async def __aenter__(self): return self
        async def __aexit__(self, exc_type, exc_val, exc_tb): pass
        async def execute(self, stmt): return MultiResult()
        async def commit(self): pass
        def add(self, instance): pass

    def multi_session_maker(): return MultiSession()
    machine.session_maker = multi_session_maker
    
    # Setup HTTPStatusError with invalid JSON
    req = Request("POST", "http://test")
    resp = Response(400, request=req, text="Not JSON")
    mock_gateway.test_new_order.side_effect = HTTPStatusError("Error", request=req, response=resp)
    
    status = await machine.process_intent("test-id", {"symbol": "BTCUSDT", "side": "BUY", "order_type": "LIMIT"})
    assert status == "TEST_ORDER_REJECTED"
    assert intent.last_error == "Error"

@pytest.mark.asyncio
async def test_process_intent_concurrent_mutation(mock_session_maker, mock_gateway):
    machine = StateMachine(mock_session_maker, mock_gateway)
    intent = ExecutionIntent(
        id="test-id",
        status="READY_FOR_TEST_ORDER",
        version=1,
        client_order_id="c1"
    )
    
    call_count = 0
    class MutatedResult:
        def scalar_one_or_none(self):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return intent
            else:
                # Second time it is retrieved (transaction 3), it's missing
                return None
                
    class MutatedSession:
        async def __aenter__(self): return self
        async def __aexit__(self, exc_type, exc_val, exc_tb): pass
        async def execute(self, stmt): return MutatedResult()
        async def commit(self): pass
        def add(self, instance): pass

    def mutated_session_maker(): return MutatedSession()
    machine.session_maker = mutated_session_maker
    
    status = await machine.process_intent("test-id", {"symbol": "BTCUSDT", "side": "BUY", "order_type": "LIMIT"})
    assert status == "MISSING"

