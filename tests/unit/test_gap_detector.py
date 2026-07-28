from datetime import UTC, datetime, timedelta

from app.market_data.gap_detector import GapDetector
from app.models.market import Candle


def create_candle(close_time: datetime) -> Candle:
    return Candle(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        close_time=close_time,
        is_closed=True
    )

def test_find_missing_ranges_no_gap():
    base_time = datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC)
    candles = [
        create_candle(base_time),
        create_candle(base_time + timedelta(minutes=15)),
        create_candle(base_time + timedelta(minutes=30))
    ]
    
    gaps = GapDetector.find_missing_ranges(candles, "15m")
    assert len(gaps) == 0

def test_find_missing_ranges_one_gap():
    base_time = datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC)
    # Missing base_time + 15m
    candles = [
        create_candle(base_time),
        create_candle(base_time + timedelta(minutes=30))
    ]
    
    gaps = GapDetector.find_missing_ranges(candles, "15m")
    assert len(gaps) == 1
    assert gaps[0].expected_close == base_time + timedelta(minutes=15)
    assert gaps[0].actual_close == base_time + timedelta(minutes=30)

def test_find_missing_ranges_duplicates():
    base_time = datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC)
    candles = [
        create_candle(base_time),
        create_candle(base_time),
        create_candle(base_time + timedelta(minutes=15))
    ]
    
    gaps = GapDetector.find_missing_ranges(candles, "15m")
    assert len(gaps) == 0
