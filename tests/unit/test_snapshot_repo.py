from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.indicators.schemas import IndicatorSnapshot
from app.market_data.snapshot_repository import SnapshotRepository
from app.models.market import MarketSnapshot


@pytest.mark.asyncio
async def test_save_snapshot_if_changed_first_time():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = SnapshotRepository(mock_session)
    
    # Mock finding latest revision (none found)
    mock_result = MagicMock()
    mock_result.scalars().first.return_value = None
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    snapshot = IndicatorSnapshot(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=datetime(2023, 1, 1, tzinfo=UTC),
        close=Decimal("100"),
        ema20=Decimal("10"),
        ema50=Decimal("5"),
        rsi14=Decimal("60"),
        atr14=Decimal("2"),
        volume=Decimal("100"),
        volume_sma20=Decimal("50"),
        history_length=100,
        warmup_complete=True,
        data_quality_flags=[],
        indicator_version="1.0.0",
        calculated_at=datetime.now(UTC),
        source_candle_updated_at=datetime.now(UTC)
    )
    
    record, is_new = await repo.save_snapshot_if_changed(snapshot)
    
    assert is_new is True
    assert record is not None
    assert record.calculation_revision == 1
    mock_session.add.assert_called_once()

@pytest.mark.asyncio
async def test_save_snapshot_if_changed_no_change():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = SnapshotRepository(mock_session)
    
    snapshot = IndicatorSnapshot(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=datetime(2023, 1, 1, tzinfo=UTC),
        close=Decimal("100"),
        ema20=Decimal("10"),
        ema50=Decimal("5"),
        rsi14=Decimal("60"),
        atr14=Decimal("2"),
        volume=Decimal("100"),
        volume_sma20=Decimal("50"),
        history_length=100,
        warmup_complete=True,
        data_quality_flags=[],
        indicator_version="1.0.0",
        calculated_at=datetime.now(UTC),
        source_candle_updated_at=datetime.now(UTC)
    )
    
    existing_record = MarketSnapshot(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=datetime(2023, 1, 1, tzinfo=UTC),
        indicator_version="1.0.0",
        calculation_revision=1,
        input_hash=snapshot.input_hash # Same hash
    )
    
    mock_result = MagicMock()
    mock_result.scalars().first.return_value = existing_record
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    record, is_new = await repo.save_snapshot_if_changed(snapshot)
    
    assert is_new is False
    assert record.calculation_revision == 1
    mock_session.add.assert_not_called()

@pytest.mark.asyncio
async def test_save_snapshot_if_changed_with_change():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = SnapshotRepository(mock_session)
    
    snapshot = IndicatorSnapshot(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=datetime(2023, 1, 1, tzinfo=UTC),
        close=Decimal("100"),
        ema20=Decimal("10"),
        ema50=Decimal("5"),
        rsi14=Decimal("60"),
        atr14=Decimal("2"),
        volume=Decimal("100"),
        volume_sma20=Decimal("50"),
        history_length=100,
        warmup_complete=True,
        data_quality_flags=[],
        indicator_version="1.0.0",
        calculated_at=datetime.now(UTC),
        source_candle_updated_at=datetime.now(UTC)
    )
    
    existing_record = MarketSnapshot(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=datetime(2023, 1, 1, tzinfo=UTC),
        indicator_version="1.0.0",
        calculation_revision=1,
        input_hash="old_hash_that_differs"
    )
    
    mock_result = MagicMock()
    mock_result.scalars().first.return_value = existing_record
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    record, is_new = await repo.save_snapshot_if_changed(snapshot)
    
    assert is_new is True
    assert record is not None
    assert record.calculation_revision == 2 # Incremented!
    mock_session.add.assert_called_once()
