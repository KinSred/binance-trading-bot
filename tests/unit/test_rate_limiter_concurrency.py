import asyncio
import time

import pytest

from app.execution.rate_limiter import BinanceRateLimiter


@pytest.mark.asyncio
async def test_rate_limiter_blocks_concurrent_requests():
    limiter = BinanceRateLimiter()
    
    start_time = time.monotonic()
    
    # First request receives 429
    await limiter.register_429_cooldown(1) # 1 second cooldown
    
    async def request_waiter():
        await limiter.wait_if_needed()
        return time.monotonic()
        
    # Launch concurrent waiters
    results = await asyncio.gather(*(request_waiter() for _ in range(5)))
    
    end_time = time.monotonic()
    
    # All should wait at least 1 second
    assert end_time - start_time >= 1.0
    for res in results:
        assert res - start_time >= 1.0

@pytest.mark.asyncio
async def test_global_418_ban_raises_error():
    limiter = BinanceRateLimiter()
    
    # IP ban for 2 seconds
    await limiter.register_418_ban(2)
    assert limiter.is_banned() is True
    
    with pytest.raises(RuntimeError, match="Binance IP Ban active"):
        await limiter.wait_if_needed()
