import asyncio
import logging
import time
from typing import Optional

from app.core.metrics import _default_metrics

logger = logging.getLogger(__name__)

class BinanceRateLimiter:
    """
    Transport-neutral cooldown manager for Binance REST and WebSocket APIs.
    Handles HTTP 429 and 418 bans by reading Retry-After headers/payloads
    and converting them into a monotonic deadline.
    Shared across REST and WS API layers.
    """
    def __init__(self):
        self._cooldown_deadline_monotonic: float = 0.0
        self._ban_circuit_open: bool = False
        self._lock = asyncio.Lock()

    async def wait_if_needed(self):
        """
        Wait if there is an active cooldown.
        If the circuit is open (418 ban), this will raise an exception
        since we should not retry until the ban expires.
        """
        async with self._lock:
            now = time.monotonic()
            
            if self._cooldown_deadline_monotonic > now:
                if self._ban_circuit_open:
                    # IP Ban circuit is open
                    sleep_time = self._cooldown_deadline_monotonic - now
                    logger.critical(f"Binance IP Ban (HTTP 418) active. Circuit open for {sleep_time:.2f}s")
                    raise RuntimeError(f"Binance IP Ban active. Try again in {sleep_time:.2f}s")
                
                # Normal 429 Cooldown
                sleep_time = self._cooldown_deadline_monotonic - now
                logger.warning(f"Binance HTTP 429 Rate Limit active. Sleeping for {sleep_time:.2f}s")
                
            # If we get here, either we didn't sleep, or we are about to sleep but no ban is active
            
        # Outside lock to not block other coroutines from checking
        # But if multiple are waiting, they all wake up at the same time.
        # This could cause a burst, but Binance limits are usually high enough.
        now = time.monotonic()
        if self._cooldown_deadline_monotonic > now and not self._ban_circuit_open:
            sleep_time = self._cooldown_deadline_monotonic - now
            await asyncio.sleep(sleep_time)

    async def register_429_cooldown(self, retry_after_seconds: int) -> None:
        """
        Register a 429 Too Many Requests cooldown.
        """
        async with self._lock:
            deadline = time.monotonic() + retry_after_seconds
            if deadline > self._cooldown_deadline_monotonic:
                self._cooldown_deadline_monotonic = deadline
                self._ban_circuit_open = False
                logger.warning(f"Registered 429 Cooldown for {retry_after_seconds} seconds")
                _default_metrics.increment_counter("binance_rate_limit_total")

    async def register_418_ban(self, retry_after_seconds: int) -> None:
        """
        Register a 418 IP Auto-Ban.
        """
        async with self._lock:
            deadline = time.monotonic() + retry_after_seconds
            if deadline > self._cooldown_deadline_monotonic:
                self._cooldown_deadline_monotonic = deadline
            self._ban_circuit_open = True
            logger.critical(f"Registered 418 IP BAN for {retry_after_seconds} seconds")
            _default_metrics.increment_counter("binance_ip_ban_total")

    def is_banned(self) -> bool:
        """Readiness check for external health probes."""
        return self._ban_circuit_open and time.monotonic() < self._cooldown_deadline_monotonic

    def in_cooldown(self) -> bool:
        """Check if currently cooling down (429 or 418)."""
        return time.monotonic() < self._cooldown_deadline_monotonic
