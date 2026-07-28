from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from app.market_data.candle_repository import CandleRepository
from app.market_data.schemas import CandleDTO


@pytest.mark.asyncio
async def test_upsert_closed_candle():
    session_mock = AsyncMock()
    repo = CandleRepository(session=session_mock)
    
    dto = CandleDTO(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        open_time=datetime(2023, 1, 1, 10, 0, 0, tzinfo=UTC),
        close_time=datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC),
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        volume=Decimal("10"),
        is_closed=True,
        source="binance_ws",
        received_at=datetime.now(UTC)
    )
    
    await repo.upsert_closed_candle(dto)
    
    # Assert session.execute was called
    session_mock.execute.assert_called_once()
    
    # Verify that there's no commit called inside the repository
    assert not session_mock.commit.called

@pytest.mark.asyncio
async def test_bulk_upsert_closed_candles():
    session_mock = AsyncMock()
    repo = CandleRepository(session=session_mock)
    
    dtos = [
        CandleDTO(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            open_time=datetime(2023, 1, 1, 10, 0, 0, tzinfo=UTC),
            close_time=datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC),
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("90"),
            close=Decimal("105"),
            volume=Decimal("10"),
            is_closed=True,
            source="binance_ws",
            received_at=datetime.now(UTC)
        ),
        CandleDTO(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            open_time=datetime(2023, 1, 1, 10, 15, 0, tzinfo=UTC),
            close_time=datetime(2023, 1, 1, 10, 29, 59, 999000, tzinfo=UTC),
            open=Decimal("105"),
            high=Decimal("115"),
            low=Decimal("95"),
            close=Decimal("110"),
            volume=Decimal("15"),
            is_closed=True,
            source="binance_ws",
            received_at=datetime.now(UTC)
        )
    ]
    
    await repo.bulk_upsert_closed_candles(dtos)
    session_mock.execute.assert_called_once()
    assert not session_mock.commit.called
