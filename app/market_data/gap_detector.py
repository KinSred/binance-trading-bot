from collections.abc import Sequence
from datetime import datetime

from app.market_data.interval import get_expected_next_candle_close
from app.models.market import Candle


class GapInfo:
    def __init__(self, expected_close: datetime, actual_close: datetime):
        self.expected_close = expected_close
        self.actual_close = actual_close
        
    def __repr__(self) -> str:
        return f"GapInfo(expected={self.expected_close}, actual={self.actual_close})"
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GapInfo):
            return NotImplemented
        return self.expected_close == other.expected_close and self.actual_close == other.actual_close

class GapDetector:
    @staticmethod
    def find_missing_ranges(candles: Sequence[Candle], timeframe: str) -> list[GapInfo]:
        """
        Takes a sequence of candles sorted by close_time ascending.
        Returns a list of gaps detected between candles.
        A gap is identified when the next candle's close_time is greater than
        the expected next close_time (current close_time + delta).
        """
        gaps: list[GapInfo] = []
        if not candles or len(candles) < 2:
            return gaps
            
        for i in range(len(candles) - 1):
            current = candles[i]
            next_candle = candles[i + 1]
            
            # Use type: ignore for Mapped column types
            expected_next_close = get_expected_next_candle_close(current.close_time, timeframe) # type: ignore
            
            if next_candle.close_time == expected_next_close:
                continue
                
            if next_candle.close_time <= current.close_time:
                continue
                
            if next_candle.close_time > expected_next_close:
                gaps.append(GapInfo(
                    expected_close=expected_next_close,
                    actual_close=next_candle.close_time  # type: ignore
                ))
                
        return gaps
