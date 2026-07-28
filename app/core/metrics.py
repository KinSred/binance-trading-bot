import logging
import time
from collections.abc import Callable
from functools import wraps
from typing import Any, Protocol

logger = logging.getLogger(__name__)

class Metrics(Protocol):
    def increment_counter(self, name: str, tags: dict[str, str] | None = None) -> None:
        ...

    def observe_duration(self, name: str, value_ms: float, tags: dict[str, str] | None = None) -> None:
        ...

    def set_gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        ...

class NoOpMetrics:
    """A no-op metrics implementation that logs at debug level for local testing."""
    
    def increment_counter(self, name: str, tags: dict[str, str] | None = None) -> None:
        logger.debug(f"METRIC INC {name} tags={tags}")

    def observe_duration(self, name: str, value_ms: float, tags: dict[str, str] | None = None) -> None:
        logger.debug(f"METRIC DURATION {name}={value_ms}ms tags={tags}")

    def set_gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        logger.debug(f"METRIC GAUGE {name}={value} tags={tags}")

# Global fallback for decorator
_default_metrics: Metrics = NoOpMetrics()

def set_default_metrics(metrics: Metrics) -> None:
    global _default_metrics
    _default_metrics = metrics

def time_execution(metric_name: str) -> Callable[[Any], Any]:
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                duration_ms = (time.perf_counter() - start) * 1000
                _default_metrics.observe_duration(metric_name, duration_ms)
                
        @wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return await func(*args, **kwargs)
            finally:
                duration_ms = (time.perf_counter() - start) * 1000
                _default_metrics.observe_duration(metric_name, duration_ms)

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper
    return decorator
