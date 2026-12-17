"""Read-only public Binance Spot market data feed (zero API keys, zero order endpoints)."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx

from app.config.settings import get_settings
from app.models.market import Candle

logger = logging.getLogger(__name__)

_SYMBOL_RE = re.compile(r"^[A-Z0-9]{4,20}$")
SUPPORTED_PUBLIC_INTERVALS: frozenset[str] = frozenset(
    {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d"}
)


class PublicFeedError(Exception):
    """Raised when the read-only public Binance market data API cannot be reached or returns an error."""


class PublicMarketDataClient:
    """
    Strictly read-only client for Binance public market data (`/api/v3/klines`, `/api/v3/ticker/price`).

    Security guarantees:
    - Never accepts or transmits API keys or HMAC signatures.
    - Never performs POST, PUT, or DELETE requests.
    - Uses `https://data-api.binance.vision` by default (dedicated market-data-only host).
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float = 8.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        cfg = get_settings()
        self.base_url = (base_url or cfg.public_market_data_base_url).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._external_client = client

    @staticmethod
    def _validate_symbol(symbol: str) -> str:
        norm = symbol.strip().upper()
        if not _SYMBOL_RE.match(norm):
            raise ValueError(f"Invalid symbol format: {symbol}")
        return norm

    @staticmethod
    def _validate_interval(interval: str) -> str:
        norm = interval.strip()
        if norm not in SUPPORTED_PUBLIC_INTERVALS:
            raise ValueError(
                f"Unsupported interval '{interval}'. Supported: {', '.join(sorted(SUPPORTED_PUBLIC_INTERVALS))}"
            )
        return norm

    async def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            if self._external_client is not None:
                resp = await self._external_client.get(url, params=params, timeout=self.timeout_seconds)
            else:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as http_client:
                    resp = await http_client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise PublicFeedError(f"Public market data request failed ({exc.__class__.__name__}): {exc}") from exc

        if resp.status_code != 200:
            raise PublicFeedError(f"Public market data returned HTTP {resp.status_code} for {path}")

        try:
            return resp.json()
        except ValueError as exc:
            raise PublicFeedError("Public market data returned invalid JSON") from exc

    async def fetch_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 300,
    ) -> list[Candle]:
        """Fetch closed historical OHLCV candles from Binance public `/api/v3/klines`."""
        norm_symbol = self._validate_symbol(symbol)
        norm_interval = self._validate_interval(interval)
        clamped_limit = max(20, min(int(limit), 1000))

        # Request 1 extra bar so we can safely drop the still-forming candle if open.
        fetch_limit = min(1000, clamped_limit + 1)
        payload = await self._get_json(
            "/api/v3/klines",
            params={"symbol": norm_symbol, "interval": norm_interval, "limit": fetch_limit},
        )
        if not isinstance(payload, list) or not payload:
            raise PublicFeedError(f"No klines returned for {norm_symbol} ({norm_interval})")

        now = datetime.now(UTC)
        candles: list[Candle] = []
        for row in payload:
            if not isinstance(row, list) or len(row) < 9:
                continue
            open_time = datetime.fromtimestamp(float(row[0]) / 1000.0, tz=UTC)
            close_time = datetime.fromtimestamp(float(row[6]) / 1000.0, tz=UTC)
            # Exclude still-open candle to maintain closed-bar discipline
            if close_time > now:
                continue
            candles.append(
                Candle(
                    exchange="binance_public",
                    symbol=norm_symbol,
                    timeframe=norm_interval,
                    open_time=open_time,
                    close_time=close_time,
                    open=Decimal(str(row[1])),
                    high=Decimal(str(row[2])),
                    low=Decimal(str(row[3])),
                    close=Decimal(str(row[4])),
                    volume=Decimal(str(row[5])),
                    quote_volume=Decimal(str(row[7])),
                    trade_count=int(row[8]),
                    is_closed=True,
                    source="binance_public_rest",
                    received_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )

        if len(candles) > clamped_limit:
            candles = candles[-clamped_limit:]

        if not candles:
            raise PublicFeedError(f"No closed klines available for {norm_symbol} ({norm_interval})")

        return candles

    async def fetch_latest_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        """Fetch latest spot ticker prices for the requested symbols via read-only public API."""
        normalized = [self._validate_symbol(s) for s in symbols]
        prices: dict[str, Decimal] = {}
        for sym in normalized:
            payload = await self._get_json("/api/v3/ticker/price", params={"symbol": sym})
            if isinstance(payload, dict) and "price" in payload:
                prices[sym] = Decimal(str(payload["price"]))
            else:
                raise PublicFeedError(f"Malformed ticker payload for {sym}")
        return prices
