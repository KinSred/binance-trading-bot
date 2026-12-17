from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.market_data.backfill_service import BackfillService
from app.market_data.binance_rest import BinanceRestClient


@pytest.mark.asyncio
async def test_backfill_symbol_success():
    mock_rest = MagicMock(spec=BinanceRestClient)
    mock_rest.get_klines = AsyncMock(return_value=[
        [
            1672531200000, "16500.5", "16550.0", "16490.0", "16520.1", "100.5",
            1672532099999, "1651000.5", 500, "50.2", "820000.1", "0"
        ]
    ])
    
    service = BackfillService(rest_client=mock_rest)
    
    # We patch repository to avoid DB calls
    with patch("app.market_data.backfill_service.CandleRepository") as mock_repo:
        mock_repo_instance = mock_repo.return_value
        mock_repo_instance.bulk_upsert_closed_candles = AsyncMock()
        
        mock_session = AsyncMock()
        
        await service.backfill_symbol(
            session=mock_session,
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            required_candles=1
        )
        
        mock_rest.get_klines.assert_called_once_with(
            symbol="BTCUSDT",
            interval="15m",
            limit=11
        )
        
        mock_repo_instance.bulk_upsert_closed_candles.assert_called_once()
        mock_session.commit.assert_called_once()
