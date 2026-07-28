import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.binance_rest import BinanceRestClient
from app.market_data.candle_mapper import CandleMapper
from app.market_data.candle_repository import CandleRepository

logger = logging.getLogger(__name__)

class BackfillService:
    def __init__(self, rest_client: BinanceRestClient):
        self.rest_client = rest_client

    async def backfill_symbol(
        self,
        session: AsyncSession,
        exchange: str,
        symbol: str,
        timeframe: str,
        required_candles: int = 50
    ) -> None:
        """
        Ensures we have at least `required_candles` recent history in DB for the symbol.
        In a real prod environment, we would also fill gaps. For MVP, we'll fetch up to `required_candles`
        from the current time backwards and upsert them.
        """
        logger.info(f"Starting backfill for {symbol} on {timeframe}")
        repo = CandleRepository(session)
        
        # Strategy: Just fetch the latest 'limit' candles via REST and bulk upsert them.
        # This guarantees we have the latest N candles before WS starts.
        # Idempotent upsert handles duplicates.
        
        try:
            # We add a buffer of +10 to ensure we have enough after processing
            limit = required_candles + 10
            
            raw_klines = await self.rest_client.get_klines(
                symbol=symbol,
                interval=timeframe,
                limit=limit
            )
            
            if not raw_klines:
                logger.warning(f"No klines returned from REST for {symbol} {timeframe}")
                return
                
            dtos = []
            for kline in raw_klines:
                try:
                    dto = CandleMapper.from_binance_rest(kline, symbol, timeframe)
                    
                    # We only want to persist strictly closed candles for history.
                    # Usually, if we don't specify endTime, the last candle from REST is the CURRENT open candle.
                    # We can filter it out by comparing close_time with current time.
                    current_time = datetime.now(UTC)
                    if dto.close_time < current_time:
                        dtos.append(dto)
                except Exception as e:
                    logger.error(f"Error mapping kline: {e}")
                    
            if dtos:
                await repo.bulk_upsert_closed_candles(dtos)
                await session.commit()
                logger.info(f"Backfilled {len(dtos)} closed candles for {symbol} {timeframe}")
            
        except Exception as e:
            logger.exception(f"Failed to backfill {symbol} {timeframe}: {e}")
            raise
