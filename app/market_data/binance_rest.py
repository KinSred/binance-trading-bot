import asyncio
import logging
from typing import Any, cast

import httpx

logger = logging.getLogger(__name__)

class BinanceRestError(Exception):
    """Base exception for Binance REST API errors."""
    pass

class BinanceRestRateLimitError(BinanceRestError):
    """Exception for 429 Too Many Requests."""
    pass

class BinanceRestClient:
    def __init__(
        self,
        base_url: str = "https://testnet.binance.vision",
        connect_timeout: int = 10,
        read_timeout: int = 10,
        max_retries: int = 3,
        backoff_initial: int = 1
    ):
        self.base_url = base_url
        self.max_retries = max_retries
        self.backoff_initial = backoff_initial
        
        timeout = httpx.Timeout(
            connect=connect_timeout,
            read=read_timeout,
            write=connect_timeout,
            pool=connect_timeout
        )
        limits = httpx.Limits(max_keepalive_connections=20, max_connections=100)
        
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            limits=limits,
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def _request(self, method: str, path: str, params: dict[str, Any] | None = None) -> Any:
        retries = 0
        backoff = self.backoff_initial
        
        while retries <= self.max_retries:
            try:
                # Bounded backoff
                if retries > 0:
                    logger.warning(f"Retrying {method} {path} (Attempt {retries}/{self.max_retries}) after {backoff}s")
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, 60)
                
                response = await self.client.request(method, path, params=params)
                
                if response.status_code == 200:
                    return response.json()
                elif response.status_code == 429:
                    # Rate limited
                    logger.error("Rate limit hit (429).")
                    raise BinanceRestRateLimitError("Rate limit hit")
                elif 400 <= response.status_code < 500:
                    # Client errors (don't retry usually)
                    if response.status_code != 429:
                        logger.error(f"Client error {response.status_code}: {response.text}")
                        raise BinanceRestError(f"Client error: {response.status_code} - {response.text}")
                else:
                    # Server errors (5xx) will raise and get caught for retry
                    response.raise_for_status()
                    
            except (httpx.RequestError, httpx.HTTPStatusError, BinanceRestRateLimitError) as e:
                # If it's a 4xx error that is NOT 429, we already raised BinanceRestError which skips retry
                if isinstance(e, BinanceRestError) and not isinstance(e, BinanceRestRateLimitError):
                    raise
                    
                if retries == self.max_retries:
                    logger.error(f"Max retries reached for {method} {path}: {e}")
                    raise BinanceRestError(f"Max retries reached: {e}") from e
                
                retries += 1
                continue
                
        raise BinanceRestError("Unknown error in _request")

    async def ping(self) -> dict[str, Any]:
        return cast(dict[str, Any], await self._request("GET", "/api/v3/ping"))

    async def get_server_time(self) -> int:
        res = await self._request("GET", "/api/v3/time")
        return cast(int, res["serverTime"])

    async def get_exchange_info(self) -> dict[str, Any]:
        return cast(dict[str, Any], await self._request("GET", "/api/v3/exchangeInfo"))

    async def get_klines(
        self,
        symbol: str,
        interval: str,
        start_time: int | None = None,
        end_time: int | None = None,
        limit: int = 1000
    ) -> list[Any]:
        params = {
            "symbol": symbol.upper(),
            "interval": interval,
            "limit": limit
        }
        if start_time is not None:
            params["startTime"] = start_time
        if end_time is not None:
            params["endTime"] = end_time
            
        return cast(list[Any], await self._request("GET", "/api/v3/klines", params=params))
