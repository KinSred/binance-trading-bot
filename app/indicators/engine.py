import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from app.indicators.atr import ATR
from app.indicators.ema import EMA
from app.indicators.rsi import RSI
from app.indicators.schemas import IndicatorSnapshot
from app.market_data.gap_detector import GapDetector
from app.models.market import Candle

logger = logging.getLogger(__name__)

class IndicatorEngine:
    INDICATOR_VERSION = "1.0.0"

    def __init__(
        self,
        ema_fast_period: int = 20,
        ema_slow_period: int = 50,
        rsi_period: int = 14,
        atr_period: int = 14,
    ) -> None:
        self.ema_fast_period = ema_fast_period
        self.ema_slow_period = ema_slow_period
        self.rsi_period = rsi_period
        self.atr_period = atr_period
        self.ema20 = EMA(ema_fast_period)
        self.ema50 = EMA(ema_slow_period)
        self.rsi14 = RSI(rsi_period)
        self.atr14 = ATR(atr_period)

    def calculate(self, candles: Sequence[Candle], timeframe: str) -> IndicatorSnapshot | None:
        if not candles:
            return None
            
        target_candle = candles[-1]
        
        flags: list[str] = []
        gaps = GapDetector.find_missing_ranges(candles, timeframe)
        if gaps:
            flags.append("DATA_GAP_UNRESOLVED")
            
        # Using type: ignore due to SQLAlchemy Mapped typing mismatch in older versions
        closes: Sequence[Decimal] = [c.close for c in candles]  # type: ignore
        highs: Sequence[Decimal] = [c.high for c in candles]    # type: ignore
        lows: Sequence[Decimal] = [c.low for c in candles]      # type: ignore
        volumes: Sequence[Decimal] = [c.volume for c in candles]  # type: ignore
        
        ema20_val = self.ema20.calculate(closes)
        ema50_val = self.ema50.calculate(closes)
        rsi14_val = self.rsi14.calculate(closes)
        atr14_val = self.atr14.calculate(highs, lows, closes)
        
        volume_sma20 = None
        if len(volumes) >= 20:
            volume_sma20 = sum(volumes[-20:]) / Decimal("20")
            
        warmup_complete = all(v is not None for v in [ema50_val, rsi14_val, atr14_val, volume_sma20])
        if gaps:
            warmup_complete = False
            
        snapshot = IndicatorSnapshot(
            exchange=target_candle.exchange,  # type: ignore
            symbol=target_candle.symbol,      # type: ignore
            timeframe=target_candle.timeframe,  # type: ignore
            candle_close_time=target_candle.close_time,  # type: ignore
            close=target_candle.close,        # type: ignore
            ema20=ema20_val,
            ema50=ema50_val,
            rsi14=rsi14_val,
            atr14=atr14_val,
            volume=target_candle.volume,      # type: ignore
            volume_sma20=volume_sma20,
            history_length=len(candles),
            warmup_complete=warmup_complete,
            data_quality_flags=flags,
            indicator_version=self.INDICATOR_VERSION,
            calculated_at=datetime.now(UTC),
            source_candle_updated_at=getattr(target_candle, "updated_at", None) or datetime.now(UTC)
        )
        return snapshot
