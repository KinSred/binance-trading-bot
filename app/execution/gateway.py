import logging
import time
from typing import Any, cast

import httpx
from pydantic import SecretStr

from app.core.metrics import _default_metrics
from app.execution.clock import ExchangeClock
from app.execution.signer import SignedRequestService

logger = logging.getLogger(__name__)

class BinanceSpotGateway:
    """
    Gateway for executing test orders and fetching account data on Binance Spot Testnet.
    Phase 5A strictly forbids real order execution.
    """
    def __init__(
        self,
        api_key: SecretStr,
        api_secret: SecretStr,
        base_url: str = "https://testnet.binance.vision",
        clock: ExchangeClock | None = None
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.signer = SignedRequestService(api_secret.get_secret_value())
        self.clock = clock or ExchangeClock()
        
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"X-MBX-APIKEY": self.api_key.get_secret_value()},
            timeout=10.0,
            follow_redirects=False
        )
        
    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self.client.aclose()
        
    async def ping(self) -> bool:
        """Test connectivity to the REST API."""
        try:
            response = await self.client.get("/api/v3/ping")
            response.raise_for_status()
            return True
        except httpx.HTTPError:
            return False
            
    async def get_server_time(self) -> int:
        """
        Get server time and sync the exchange clock.
        Returns the server time in ms.
        """
        request_time = int(time.time() * 1000)
        response = await self.client.get("/api/v3/time")
        receive_time = int(time.time() * 1000)
        
        response.raise_for_status()
        data = response.json()
        server_time = int(data["serverTime"])

        self.clock.record_sync(request_time, receive_time, server_time)
        offset = self.clock.offset_ms or 0
        _default_metrics.set_gauge("clock_offset_ms", offset)

        return server_time

    async def get_exchange_info(self, symbol: str | None = None) -> dict[str, Any]:
        """Fetch exchange information and filters."""
        params: dict[str, Any] = {}
        if symbol:
            params["symbol"] = symbol

        response = await self.client.get("/api/v3/exchangeInfo", params=params)
        response.raise_for_status()
        return cast(dict[str, Any], response.json())
        
    async def _signed_request(self, method: str, endpoint: str, params: dict[str, Any]) -> Any:
        """
        Execute a signed request to the given endpoint.
        """
        # Ensure clock is synced
        if self.clock.is_stale():
            await self.get_server_time()
            
        # Add timestamp
        params["timestamp"] = self.clock.get_server_time_ms()
        
        query_string = self.signer.generate_signed_query(params)
        
        _default_metrics.increment_counter("signed_requests_total", {"method": method})
        
        if method == "GET":
            url = f"{endpoint}?{query_string}"
            response = await self.client.get(url)
        elif method == "POST":
            response = await self.client.post(endpoint, content=query_string, headers={"Content-Type": "application/x-www-form-urlencoded"})
        elif method == "DELETE":
            url = f"{endpoint}?{query_string}"
            response = await self.client.delete(url)
        else:
            _default_metrics.increment_counter("signed_request_failures_total")
            raise ValueError(f"Unsupported method: {method}")
            
        try:
            response.raise_for_status()
        except Exception:
            _default_metrics.increment_counter("signed_request_failures_total")
            raise
            
        return response.json()
        
    async def get_account(self) -> dict[str, Any]:
        """Get current account information."""
        return cast(dict[str, Any], await self._signed_request("GET", "/api/v3/account", {}))

    async def get_open_orders(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Get all open orders on a symbol."""
        params: dict[str, Any] = {}
        if symbol:
            params["symbol"] = symbol
        return cast(list[dict[str, Any]], await self._signed_request("GET", "/api/v3/openOrders", params))

    async def get_order(
        self, symbol: str, order_id: int | None = None, orig_client_order_id: str | None = None
    ) -> dict[str, Any]:
        """Check an order's status."""
        params: dict[str, Any] = {"symbol": symbol}
        if order_id:
            params["orderId"] = order_id
        if orig_client_order_id:
            params["origClientOrderId"] = orig_client_order_id
        return cast(dict[str, Any], await self._signed_request("GET", "/api/v3/order", params))

    async def get_my_trades(self, symbol: str, limit: int = 500) -> list[dict[str, Any]]:
        """Get trades for a specific account and symbol."""
        params: dict[str, Any] = {"symbol": symbol, "limit": limit}
        return cast(list[dict[str, Any]], await self._signed_request("GET", "/api/v3/myTrades", params))

    async def test_new_order(self, params: dict[str, Any]) -> dict[str, Any]:
        """
        Test new order creation and signature/recvWindow long.
        Creates and validates a new order but does not send it into the matching engine.
        """
        _default_metrics.increment_counter("test_orders_total")
        return cast(dict[str, Any], await self._signed_request("POST", "/api/v3/order/test", params))
        

