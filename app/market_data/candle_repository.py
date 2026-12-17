import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.schemas import CandleDTO
from app.models.market import Candle

logger = logging.getLogger(__name__)

class CandleRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_latest_closed_candle(self, exchange: str, symbol: str, timeframe: str) -> Candle | None:
        stmt = (
            select(Candle)
            .where(
                Candle.exchange == exchange,
                Candle.symbol == symbol,
                Candle.timeframe == timeframe,
                Candle.is_closed.is_(True)
            )
            .order_by(Candle.close_time.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_candles(self, exchange: str, symbol: str, timeframe: str, limit: int = 100) -> Sequence[Candle]:
        stmt = (
            select(Candle)
            .where(
                Candle.exchange == exchange,
                Candle.symbol == symbol,
                Candle.timeframe == timeframe
            )
            .order_by(Candle.close_time.asc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_candles_between(
        self, exchange: str, symbol: str, timeframe: str, start_time: datetime, end_time: datetime
    ) -> Sequence[Candle]:
        stmt = (
            select(Candle)
            .where(
                Candle.exchange == exchange,
                Candle.symbol == symbol,
                Candle.timeframe == timeframe,
                cast(Any, Candle.close_time) >= start_time,
                cast(Any, Candle.close_time) <= end_time
            )
            .order_by(Candle.close_time.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def count_candles_between(
        self, exchange: str, symbol: str, timeframe: str, start_time: datetime, end_time: datetime
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(Candle)
            .where(
                Candle.exchange == exchange,
                Candle.symbol == symbol,
                Candle.timeframe == timeframe,
                cast(Any, Candle.close_time) >= start_time,
                cast(Any, Candle.close_time) <= end_time
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one() or 0

    async def upsert_closed_candle(self, dto: CandleDTO) -> None:
        stmt = insert(Candle).values(
            exchange=dto.exchange,
            symbol=dto.symbol,
            timeframe=dto.timeframe,
            open_time=dto.open_time,
            close_time=dto.close_time,
            open=dto.open,
            high=dto.high,
            low=dto.low,
            close=dto.close,
            volume=dto.volume,
            quote_volume=dto.quote_volume,
            trade_count=dto.trade_count,
            is_closed=dto.is_closed,
            source=dto.source,
            received_at=dto.received_at
        )

        update_dict = {
            "open": stmt.excluded.open,
            "high": stmt.excluded.high,
            "low": stmt.excluded.low,
            "close": stmt.excluded.close,
            "volume": stmt.excluded.volume,
            "quote_volume": stmt.excluded.quote_volume,
            "trade_count": stmt.excluded.trade_count,
            "is_closed": stmt.excluded.is_closed,
            "source": stmt.excluded.source,
            "received_at": stmt.excluded.received_at
        }
        
        upsert_stmt = stmt.on_conflict_do_update(
            index_elements=['exchange', 'symbol', 'timeframe', 'close_time'],
            set_=update_dict
        )
        
        await self.session.execute(upsert_stmt)

    async def bulk_upsert_closed_candles(self, dtos: list[CandleDTO]) -> None:
        if not dtos:
            return
            
        values_list = []
        for dto in dtos:
            values_list.append({
                "exchange": dto.exchange,
                "symbol": dto.symbol,
                "timeframe": dto.timeframe,
                "open_time": dto.open_time,
                "close_time": dto.close_time,
                "open": dto.open,
                "high": dto.high,
                "low": dto.low,
                "close": dto.close,
                "volume": dto.volume,
                "quote_volume": dto.quote_volume,
                "trade_count": dto.trade_count,
                "is_closed": dto.is_closed,
                "source": dto.source,
                "received_at": dto.received_at
            })
            
        stmt = insert(Candle).values(values_list)
        update_dict = {
            "open": stmt.excluded.open,
            "high": stmt.excluded.high,
            "low": stmt.excluded.low,
            "close": stmt.excluded.close,
            "volume": stmt.excluded.volume,
            "quote_volume": stmt.excluded.quote_volume,
            "trade_count": stmt.excluded.trade_count,
            "is_closed": stmt.excluded.is_closed,
            "source": stmt.excluded.source,
            "received_at": stmt.excluded.received_at
        }
        
        upsert_stmt = stmt.on_conflict_do_update(
            index_elements=['exchange', 'symbol', 'timeframe', 'close_time'],
            set_=update_dict
        )
        
        await self.session.execute(upsert_stmt)
