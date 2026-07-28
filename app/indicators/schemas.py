import hashlib
import json
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class IndicatorSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    exchange: str
    symbol: str
    timeframe: str
    candle_close_time: datetime
    close: Decimal
    ema20: Decimal | None
    ema50: Decimal | None
    rsi14: Decimal | None
    atr14: Decimal | None
    volume: Decimal
    volume_sma20: Decimal | None
    history_length: int
    warmup_complete: bool
    data_quality_flags: list[str]
    indicator_version: str
    calculated_at: datetime
    source_candle_updated_at: datetime
    
    @property
    def input_hash(self) -> str:
        data = {
            "exchange": self.exchange,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "candle_close_time": self.candle_close_time.isoformat(),
            "close": str(self.close),
            "ema20": str(self.ema20) if self.ema20 else None,
            "ema50": str(self.ema50) if self.ema50 else None,
            "rsi14": str(self.rsi14) if self.rsi14 else None,
            "atr14": str(self.atr14) if self.atr14 else None,
            "volume": str(self.volume),
            "volume_sma20": str(self.volume_sma20) if self.volume_sma20 else None,
            "warmup_complete": self.warmup_complete,
            "flags": sorted(self.data_quality_flags),
            "indicator_version": self.indicator_version
        }
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()
