import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models.market import MarketSnapshot
from app.strategy.engine import StrategyEngine
from app.strategy.schemas import CandidateAction, PositionContext


def _make_snapshot(
    close: str = "100",
    ema20: str | None = "90",
    ema50: str | None = "80",
    rsi14: str | None = "60",
    volume: str = "1000",
    volume_sma20: str | None = "500",
    warmup_complete: bool = True,
    candle_time: datetime | None = None
) -> MarketSnapshot:
    if candle_time is None:
        candle_time = datetime(2023, 1, 1, 10, 0, tzinfo=UTC)
        
    return MarketSnapshot(
        id=uuid.uuid4(),
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=candle_time,
        indicator_version="1.0.0",
        input_hash="testhash",
        source_candle_updated_at=datetime.now(UTC),
        calculation_revision=1,
        close=Decimal(close),
        volume=Decimal(volume),
        ema20=Decimal(ema20) if ema20 else None,
        ema50=Decimal(ema50) if ema50 else None,
        rsi14=Decimal(rsi14) if rsi14 else None,
        atr14=Decimal("10"),
        volume_sma20=Decimal(volume_sma20) if volume_sma20 else None,
        warmup_complete=warmup_complete,
        data_quality_flags=[]
    )

def test_engine_enter_long():
    engine = StrategyEngine()
    snapshot = _make_snapshot(
        close="100",
        ema20="90",
        ema50="80",
        rsi14="60",
        volume="1000",
        volume_sma20="500"
    )
    position = PositionContext(is_open=False)
    eval_time = snapshot.candle_close_time + timedelta(seconds=1)
    
    dto = engine.evaluate(snapshot, position, eval_time)
    assert dto.action == CandidateAction.ENTER_LONG
    assert dto.confidence == 1.0

def test_engine_hold_rsi_too_high():
    engine = StrategyEngine()
    snapshot = _make_snapshot(rsi14="70") # > 68
    position = PositionContext(is_open=False)
    eval_time = snapshot.candle_close_time + timedelta(seconds=1)
    
    dto = engine.evaluate(snapshot, position, eval_time)
    assert dto.action == CandidateAction.HOLD
    assert "RSI 70 outside [50, 68]" in dto.reasons

def test_engine_exit():
    engine = StrategyEngine()
    # Price below EMA20
    snapshot = _make_snapshot(close="85", ema20="90")
    position = PositionContext(is_open=True, entry_price=Decimal("80"), quantity=Decimal("1"), side="LONG")
    eval_time = snapshot.candle_close_time + timedelta(seconds=1)
    
    dto = engine.evaluate(snapshot, position, eval_time)
    assert dto.action == CandidateAction.EXIT
    assert dto.confidence == 1.0

def test_engine_stale_snapshot():
    engine = StrategyEngine(stale_tolerance_seconds=300)
    snapshot = _make_snapshot()
    position = PositionContext(is_open=False)
    
    # 6 minutes later
    eval_time = snapshot.candle_close_time + timedelta(minutes=6)
    
    dto = engine.evaluate(snapshot, position, eval_time)
    assert dto.action == CandidateAction.HOLD
    assert any("stale" in r for r in dto.reasons)

def test_engine_warmup_incomplete():
    engine = StrategyEngine()
    snapshot = _make_snapshot(warmup_complete=False)
    position = PositionContext(is_open=False)
    eval_time = snapshot.candle_close_time + timedelta(seconds=1)
    
    dto = engine.evaluate(snapshot, position, eval_time)
    assert dto.action == CandidateAction.HOLD
    assert "Indicators warmup not complete" in dto.reasons
