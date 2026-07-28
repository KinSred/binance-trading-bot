import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.indicators.schemas import IndicatorSnapshot
from app.models.market import MarketSnapshot

logger = logging.getLogger(__name__)

class SnapshotRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def save_snapshot_if_changed(self, snapshot: IndicatorSnapshot) -> tuple[MarketSnapshot | None, bool]:
        """
        Saves the snapshot if it's the first time we see it, or if the input_hash has changed.
        Returns (MarketSnapshot, is_new_revision).
        If is_new_revision is True, the caller should run the Strategy Engine.
        """
        # Find latest revision
        stmt = select(MarketSnapshot).where(
            MarketSnapshot.exchange == snapshot.exchange,
            MarketSnapshot.symbol == snapshot.symbol,
            MarketSnapshot.timeframe == snapshot.timeframe,
            MarketSnapshot.candle_close_time == snapshot.candle_close_time,
            MarketSnapshot.indicator_version == snapshot.indicator_version
        ).order_by(MarketSnapshot.calculation_revision.desc()).limit(1)
        
        result = await self.session.execute(stmt)
        latest_record = result.scalars().first()
        
        next_revision = 1
        
        if latest_record:
            if latest_record.input_hash == snapshot.input_hash:
                # No change, no new revision needed
                return latest_record, False
            next_revision = latest_record.calculation_revision + 1
            
        # Create new record
        new_record = MarketSnapshot(
            exchange=snapshot.exchange,
            symbol=snapshot.symbol,
            timeframe=snapshot.timeframe,
            candle_close_time=snapshot.candle_close_time,
            indicator_version=snapshot.indicator_version,
            input_hash=snapshot.input_hash,
            source_candle_updated_at=snapshot.source_candle_updated_at,
            calculation_revision=next_revision,
            close=snapshot.close,
            volume=snapshot.volume,
            ema20=snapshot.ema20,
            ema50=snapshot.ema50,
            rsi14=snapshot.rsi14,
            atr14=snapshot.atr14,
            volume_sma20=snapshot.volume_sma20,
            warmup_complete=snapshot.warmup_complete,
            data_quality_flags=snapshot.data_quality_flags
        )
        
        self.session.add(new_record)
        return new_record, True
