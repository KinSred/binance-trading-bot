from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.market_data.schemas import CandleDTO


class CandleMapper:
    @staticmethod
    def from_binance_rest(payload: list[Any], symbol: str, timeframe: str) -> CandleDTO:
        open_time = datetime.fromtimestamp(payload[0] / 1000.0, tz=UTC)
        close_time = datetime.fromtimestamp(payload[6] / 1000.0, tz=UTC)
        
        return CandleDTO(
            exchange="binance_testnet",
            symbol=symbol.upper(),
            timeframe=timeframe,
            open_time=open_time,
            close_time=close_time,
            open=Decimal(str(payload[1])),
            high=Decimal(str(payload[2])),
            low=Decimal(str(payload[3])),
            close=Decimal(str(payload[4])),
            volume=Decimal(str(payload[5])),
            quote_volume=Decimal(str(payload[7])),
            trade_count=int(payload[8]),
            taker_buy_base_volume=Decimal(str(payload[9])),
            taker_buy_quote_volume=Decimal(str(payload[10])),
            is_closed=True,
            source="binance_rest",
            received_at=datetime.now(UTC)
        )

    @staticmethod
    def from_binance_ws(payload: dict[str, Any]) -> CandleDTO:
        if "data" in payload and "stream" in payload:
            event = payload["data"]
        else:
            event = payload
            
        k = event.get("k", {})
        
        open_time = datetime.fromtimestamp(k.get("t", 0) / 1000.0, tz=UTC)
        close_time = datetime.fromtimestamp(k.get("T", 0) / 1000.0, tz=UTC)
        symbol = event.get("s", "").upper()
        
        return CandleDTO(
            exchange="binance_testnet",
            symbol=symbol,
            timeframe=k.get("i", ""),
            open_time=open_time,
            close_time=close_time,
            open=Decimal(str(k.get("o", "0"))),
            high=Decimal(str(k.get("h", "0"))),
            low=Decimal(str(k.get("l", "0"))),
            close=Decimal(str(k.get("c", "0"))),
            volume=Decimal(str(k.get("v", "0"))),
            quote_volume=Decimal(str(k.get("q", "0"))),
            trade_count=int(k.get("n", 0)),
            taker_buy_base_volume=Decimal(str(k.get("V", "0"))),
            taker_buy_quote_volume=Decimal(str(k.get("Q", "0"))),
            is_closed=bool(k.get("x", False)),
            source="binance_ws",
            received_at=datetime.now(UTC)
        )
