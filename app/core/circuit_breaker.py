import asyncio
import enum
from collections.abc import Awaitable, Callable
from typing import Any, Protocol


class CircuitState(enum.Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

class MonotonicClock(Protocol):
    def now(self) -> float: ...

class SystemClock:
    def now(self) -> float:
        return asyncio.get_running_loop().time()

class CircuitBreakerError(Exception):
    pass

class CircuitBreakerOpenException(CircuitBreakerError):  # noqa: N818
    pass


CircuitBreakerOpenError = CircuitBreakerOpenException

class FailureCategory(enum.Enum):
    NETWORK_ERROR = "NETWORK_ERROR"
    TIMEOUT = "TIMEOUT"
    HTTP_5XX = "HTTP_5XX"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"
    RATE_LIMIT = "RATE_LIMIT"
    IGNORED = "IGNORED"

class CircuitBreaker:
    def __init__(
        self,
        clock: MonotonicClock,
        failure_threshold: int = 5,
        open_timeout_secs: float = 60.0
    ):
        self._clock = clock
        self.failure_threshold = failure_threshold
        self.open_timeout_secs = open_timeout_secs
        
        self.state = CircuitState.CLOSED
        self.consecutive_failure_count = 0
        self.opened_at: float | None = None
        self.next_probe_at: float | None = None
        self.half_open_probe_in_flight = False
        self.last_failure_category: FailureCategory | None = None
        self.state_version = 0
        
        self._lock = asyncio.Lock()

    async def execute(self, func: Callable[[], Awaitable[Any]], classify_error: Callable[[Exception], FailureCategory]) -> Any:
        await self._check_circuit()
        
        try:
            result = await func()
        except asyncio.CancelledError:
            await self._release_probe_on_cancel()
            raise
        except Exception as e:
            category = classify_error(e)
            await self._record_failure(category)
            raise

        await self._record_success()
        return result

    async def _check_circuit(self) -> None:
        async with self._lock:
            now = self._clock.now()
            
            if self.state == CircuitState.OPEN:
                if self.next_probe_at is not None and now >= self.next_probe_at:
                    self.state = CircuitState.HALF_OPEN
                    self.half_open_probe_in_flight = True
                    self.state_version += 1
                    return # Granted probe
                else:
                    raise CircuitBreakerOpenException("Circuit is OPEN")
                    
            if self.state == CircuitState.HALF_OPEN:
                # Only one probe allowed
                raise CircuitBreakerOpenException("Circuit is HALF_OPEN, probe already in flight")

    async def _record_success(self) -> None:
        async with self._lock:
            if self.state == CircuitState.HALF_OPEN:
                self.state = CircuitState.CLOSED
                self.consecutive_failure_count = 0
                self.opened_at = None
                self.next_probe_at = None
                self.half_open_probe_in_flight = False
                self.state_version += 1
            elif self.state == CircuitState.CLOSED:
                self.consecutive_failure_count = 0

    async def _record_failure(self, category: FailureCategory) -> None:
        async with self._lock:
            if category == FailureCategory.IGNORED:
                if self.state == CircuitState.HALF_OPEN:
                    self.half_open_probe_in_flight = False
                    self.state = CircuitState.OPEN # Revert to open, wait for next probe
                    self.next_probe_at = self._clock.now() + self.open_timeout_secs
                    self.state_version += 1
                return

            if category == FailureCategory.RATE_LIMIT:
                # Typically rate limit has its own policy, but if we treat it as failure
                pass # Can be customized based on business rules
                
            self.last_failure_category = category
            
            if self.state == CircuitState.HALF_OPEN:
                self.state = CircuitState.OPEN
                self.opened_at = self._clock.now()
                self.next_probe_at = self.opened_at + self.open_timeout_secs
                self.half_open_probe_in_flight = False
                self.state_version += 1
            elif self.state == CircuitState.CLOSED:
                # Count failure
                if category in (FailureCategory.NETWORK_ERROR, FailureCategory.TIMEOUT, FailureCategory.HTTP_5XX, FailureCategory.DEPENDENCY_UNAVAILABLE):
                    self.consecutive_failure_count += 1
                    if self.consecutive_failure_count >= self.failure_threshold:
                        self.state = CircuitState.OPEN
                        self.opened_at = self._clock.now()
                        self.next_probe_at = self.opened_at + self.open_timeout_secs
                        self.state_version += 1

    async def _release_probe_on_cancel(self) -> None:
        async with self._lock:
            if self.state == CircuitState.HALF_OPEN and self.half_open_probe_in_flight:
                # Cancellation does not count as failure. Re-allow probe.
                self.state = CircuitState.OPEN
                self.half_open_probe_in_flight = False
                # Allow immediately since it was cancelled, not failed
                self.next_probe_at = self._clock.now()
                self.state_version += 1
