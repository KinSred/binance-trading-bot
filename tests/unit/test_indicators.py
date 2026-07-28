from datetime import UTC, datetime
from decimal import Decimal

from app.indicators.atr import ATR
from app.indicators.ema import EMA
from app.indicators.engine import IndicatorEngine
from app.indicators.rsi import RSI
from app.models.market import Candle


def test_ema_calculation():
    # Simple test for EMA
    ema = EMA(period=3)
    closes = [Decimal("10"), Decimal("20"), Decimal("30"), Decimal("40"), Decimal("50")]
    
    # First 3 values: 10, 20, 30 -> SMA = 20
    # Next value: 40. Alpha = 2 / (3 + 1) = 0.5
    # EMA = (40 - 20) * 0.5 + 20 = 30
    # Next value: 50
    # EMA = (50 - 30) * 0.5 + 30 = 40
    result = ema.calculate(closes)
    assert result == Decimal("40")
    
    # Not enough data
    assert ema.calculate([Decimal("10"), Decimal("20")]) is None

def test_ema_not_wilder() -> None:
    # Prove that EMA does NOT use Wilder's alpha = 1 / period
    ema = EMA(period=3)
    closes = [Decimal("10"), Decimal("20"), Decimal("30"), Decimal("40")]
    
    result = ema.calculate(closes)
    # Our EMA uses alpha = 2 / 4 = 0.5. Result should be 30.
    # Wilder's smoothing uses alpha = 1 / 3. Result would be: (40 - 20) * (1/3) + 20 = 26.666...
    assert result == Decimal("30")
    assert result != Decimal("26.66666666666666666666666667")

def test_rsi_calculation():
    rsi = RSI(period=3)
    # Trends up perfectly
    closes_up = [Decimal("10"), Decimal("20"), Decimal("30"), Decimal("40"), Decimal("50")]
    result_up = rsi.calculate(closes_up)
    assert result_up == Decimal("100")
    
    # Trends down perfectly
    closes_down = [Decimal("50"), Decimal("40"), Decimal("30"), Decimal("20"), Decimal("10")]
    result_down = rsi.calculate(closes_down)
    assert result_down == Decimal("0")
    
    # Flat
    closes_flat = [Decimal("50"), Decimal("50"), Decimal("50"), Decimal("50"), Decimal("50")]
    result_flat = rsi.calculate(closes_flat)
    assert result_flat == Decimal("50")

def test_atr_calculation():
    atr = ATR(period=3)
    highs = [Decimal("15"), Decimal("25"), Decimal("35"), Decimal("45"), Decimal("55")]
    lows = [Decimal("5"), Decimal("15"), Decimal("25"), Decimal("35"), Decimal("45")]
    closes = [Decimal("10"), Decimal("20"), Decimal("30"), Decimal("40"), Decimal("50")]
    
    # TRs:
    # index 1: high=25, low=15, prev_close=10. TR = max(10, 15, 5) = 15
    # index 2: high=35, low=25, prev_close=20. TR = max(10, 15, 5) = 15
    # index 3: high=45, low=35, prev_close=30. TR = max(10, 15, 5) = 15
    # seed (index 1 to 3) avg_tr = (15 + 15 + 15) / 3 = 15
    # index 4: TR = 15. avg_tr = (15 * 2 + 15) / 3 = 15
    result = atr.calculate(highs, lows, closes)
    assert result == Decimal("15")

def test_engine_warmup_incomplete():
    engine = IndicatorEngine()
    # Provide fewer than 50 candles (EMA50 requires 50)
    candles = [
        Candle(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            close_time=datetime(2023, 1, 1, 10, 15, 0, tzinfo=UTC),
            open=Decimal("10"), high=Decimal("15"), low=Decimal("5"), close=Decimal("10"), volume=Decimal("1"),
            is_closed=True
        ) for _ in range(40)
    ]
    
    snapshot = engine.calculate(candles, "15m")
    assert snapshot is not None
    assert snapshot.warmup_complete is False
    assert snapshot.ema50 is None

def test_engine_warmup_complete():
    engine = IndicatorEngine()
    candles = [
        Candle(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            close_time=datetime(2023, 1, 1, 10, 15, 0, tzinfo=UTC),
            open=Decimal("10"), high=Decimal("15"), low=Decimal("5"), close=Decimal("10"), volume=Decimal("1"),
            is_closed=True
        ) for _ in range(60)
    ]
    
    # Fix close_times to avoid gaps
    from datetime import timedelta
    base_time = datetime(2023, 1, 1, 0, 0, 0, tzinfo=UTC)
    for i, c in enumerate(candles):
        c.close_time = base_time + timedelta(minutes=15 * i)
        
    snapshot = engine.calculate(candles, "15m")
    assert snapshot is not None
    assert snapshot.warmup_complete is True
    assert snapshot.ema50 is not None
    assert snapshot.rsi14 is not None
    assert snapshot.atr14 is not None
    assert snapshot.volume_sma20 is not None
    assert "DATA_GAP_UNRESOLVED" not in snapshot.data_quality_flags
