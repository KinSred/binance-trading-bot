import logging
import uuid
from datetime import UTC, datetime

import redis.asyncio as redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.binance_rest import BinanceRestClient
from app.market_data.candle_mapper import CandleMapper
from app.market_data.candle_repository import CandleRepository
from app.market_data.gap_detector import GapInfo
from app.models.gap import GapRepairRequest, GapRepairStatus

logger = logging.getLogger(__name__)

class GapRepairService:
    def __init__(self, rest_client: BinanceRestClient, redis_client: redis.Redis):
        self.rest_client = rest_client
        self.redis = redis_client

    async def record_gaps(self, session: AsyncSession, exchange: str, symbol: str, timeframe: str, gaps: list[GapInfo]) -> None:
        """Called immediately when a gap is detected realtime."""
        for gap in gaps:
            # Check if this exact gap is already pending to avoid duplicates
            stmt = select(GapRepairRequest).where(
                GapRepairRequest.exchange == exchange,
                GapRepairRequest.symbol == symbol,
                GapRepairRequest.timeframe == timeframe,
                GapRepairRequest.expected_close_time == gap.expected_close,
                GapRepairRequest.actual_close_time == gap.actual_close,
                GapRepairRequest.status.in_([GapRepairStatus.PENDING, GapRepairStatus.IN_PROGRESS])
            )
            result = await session.execute(stmt)
            if result.scalars().first() is None:
                request = GapRepairRequest(
                    exchange=exchange,
                    symbol=symbol,
                    timeframe=timeframe,
                    expected_close_time=gap.expected_close,
                    actual_close_time=gap.actual_close
                )
                session.add(request)
        await session.commit()

    async def process_pending_requests(self, session: AsyncSession) -> None:
        """Periodic sweep to find gaps that need repairing."""
        stmt = select(GapRepairRequest).where(GapRepairRequest.status == GapRepairStatus.PENDING).limit(100)
        result = await session.execute(stmt)
        requests = result.scalars().all()
        
        for request in requests:
            await self._attempt_repair(session, request)

    async def _attempt_repair(self, session: AsyncSession, request: GapRepairRequest) -> None:
        lock_key = f"gap_repair_lock:{request.exchange}:{request.symbol}:{request.timeframe}"
        owner_token = str(uuid.uuid4())
        
        # 1. Acquire Redis Lock with TTL
        acquired = await self.redis.set(lock_key, owner_token, nx=True, ex=60)
        if not acquired:
            logger.debug(f"Could not acquire lock for {lock_key}, skipping.")
            return

        try:
            # Double check status inside lock
            await session.refresh(request)
            if request.status != GapRepairStatus.PENDING:
                return
                
            request.status = GapRepairStatus.IN_PROGRESS
            request.attempts += 1
            await session.commit()
            
            logger.info(f"Repairing gap for {request.symbol} {request.timeframe} from {request.expected_close_time} to {request.actual_close_time}")
            
            # Fetch from REST
            start_ts = int(request.expected_close_time.timestamp() * 1000)
            end_ts = int(request.actual_close_time.timestamp() * 1000)
            
            # Note: actual_close_time is the candle AFTER the gap. We don't need to re-fetch it, but fetching up to it is safe.
            raw_klines = await self.rest_client.get_klines(
                symbol=request.symbol,
                interval=request.timeframe,
                start_time=start_ts,
                end_time=end_ts,
                limit=1000
            )
            
            if not raw_klines:
                raise ValueError(f"No klines returned from REST for {request.symbol} in gap range.")
                
            dtos = []
            current_time = datetime.now(UTC)
            for kline in raw_klines:
                dto = CandleMapper.from_binance_rest(kline, request.symbol, request.timeframe)
                if dto.close_time < current_time:  # strict closed only
                    dtos.append(dto)
                    
            if dtos:
                repo = CandleRepository(session)
                await repo.bulk_upsert_closed_candles(dtos)
                
            request.status = GapRepairStatus.COMPLETED
            await session.commit()
            logger.info(f"Successfully repaired gap for {request.symbol} {request.timeframe} with {len(dtos)} candles.")
            
        except Exception as e:
            logger.error(f"Failed to repair gap {request.id}: {e}")
            request.status = GapRepairStatus.FAILED if request.attempts >= 3 else GapRepairStatus.PENDING
            request.last_error = str(e)
            await session.commit()
        finally:
            # 2. Release Redis Lock (Atomic compare-and-delete via Lua script)
            lua_script = """
            if redis.call("get", KEYS[1]) == ARGV[1] then
                return redis.call("del", KEYS[1])
            else
                return 0
            end
            """
            await self.redis.eval(lua_script, 1, lock_key, owner_token)  # type: ignore
