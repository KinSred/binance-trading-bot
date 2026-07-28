import asyncio

import pytest

from app.core.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerOpenException,
    CircuitState,
    FailureCategory,
)


class FakeClock:
    def __init__(self):
        self._now = 0.0
    def now(self) -> float:
        return self._now
    def advance(self, secs: float):
        self._now += secs

def classify_test_error(e: Exception) -> FailureCategory:
    if isinstance(e, ValueError):
        return FailureCategory.IGNORED
    if isinstance(e, ConnectionError):
        return FailureCategory.NETWORK_ERROR
    return FailureCategory.IGNORED

@pytest.mark.asyncio
async def test_circuit_breaker_transitions():
    clock = FakeClock()
    cb = CircuitBreaker(clock=clock, failure_threshold=2, open_timeout_secs=10.0)

    # 1. Closed state successes
    async def success(): return "ok"
    assert await cb.execute(success, classify_test_error) == "ok"
    assert cb.state == CircuitState.CLOSED

    # 2. Failure -> still CLOSED
    async def fail(): raise ConnectionError()
    with pytest.raises(ConnectionError):
        await cb.execute(fail, classify_test_error)
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failure_count == 1

    # 3. Second failure -> OPEN
    with pytest.raises(ConnectionError):
        await cb.execute(fail, classify_test_error)
    assert cb.state == CircuitState.OPEN
    assert cb.consecutive_failure_count == 2
    assert cb.next_probe_at == 10.0

    # 4. Try execute while OPEN -> raise CircuitBreakerOpenException
    with pytest.raises(CircuitBreakerOpenException):
        await cb.execute(success, classify_test_error)

    # 5. Advance clock -> HALF_OPEN probe allowed
    clock.advance(10.1)
    
    # We will simulate a slow probe to test concurrency
    async def slow_success():
        await asyncio.sleep(0.1)
        return "slow_ok"

    # Start probe
    task = asyncio.create_task(cb.execute(slow_success, classify_test_error))
    
    # Give event loop a chance to run so task enters `execute` and checks circuit
    await asyncio.sleep(0.01)
    
    # Circuit should be HALF_OPEN and probe in flight
    assert cb.state == CircuitState.HALF_OPEN
    assert cb.half_open_probe_in_flight is True
    
    # Another execute should fail immediately
    with pytest.raises(CircuitBreakerOpenException):
        await cb.execute(success, classify_test_error)
        
    res = await task
    assert res == "slow_ok"
    
    # Success -> CLOSED
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failure_count == 0
    assert cb.half_open_probe_in_flight is False

@pytest.mark.asyncio
async def test_circuit_breaker_cancellation():
    clock = FakeClock()
    cb = CircuitBreaker(clock=clock, failure_threshold=1, open_timeout_secs=10.0)
    
    async def fail(): raise ConnectionError()
    with pytest.raises(ConnectionError):
        await cb.execute(fail, classify_test_error)
        
    assert cb.state == CircuitState.OPEN
    clock.advance(10.1)
    
    async def slow_probe():
        await asyncio.sleep(1)
        
    task = asyncio.create_task(cb.execute(slow_probe, classify_test_error))
    await asyncio.sleep(0.01)
    
    assert cb.state == CircuitState.HALF_OPEN
    assert cb.half_open_probe_in_flight is True
    
    # Cancel the probe
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
        
    # Circuit should allow probe again immediately
    assert cb.state == CircuitState.OPEN
    assert cb.half_open_probe_in_flight is False
    assert cb.next_probe_at == clock.now()

@pytest.mark.asyncio
async def test_circuit_breaker_ignored_error():
    clock = FakeClock()
    cb = CircuitBreaker(clock=clock, failure_threshold=1, open_timeout_secs=10.0)
    
    async def ignored_fail(): raise ValueError("Ignored")
    with pytest.raises(ValueError):
        await cb.execute(ignored_fail, classify_test_error)
        
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failure_count == 0
