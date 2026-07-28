import asyncio
import logging
import signal
import sys
from datetime import UTC, datetime
from typing import Any

from app.ai.client import FakeAIReviewerClient
from app.ai.review_repository import AIReviewRepository
from app.ai.reviewer_service import ReviewerService
from app.config.settings import settings
from app.db.session import async_session_maker
from app.indicators.engine import IndicatorEngine
from app.market_data.backfill_service import BackfillService
from app.market_data.binance_rest import BinanceRestClient
from app.market_data.binance_ws import BinanceWebSocketManager
from app.market_data.candle_mapper import CandleMapper
from app.market_data.candle_repository import CandleRepository
from app.market_data.candle_validator import CandleValidator
from app.market_data.gap_repair_service import GapRepairService
from app.market_data.snapshot_repository import SnapshotRepository
from app.strategy.candidate_repository import CandidateRepository
from app.strategy.engine import StrategyEngine
from app.strategy.schemas import PositionContext

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("worker")

class MarketDataWorker:
    def __init__(self) -> None:
        self.rest_client = BinanceRestClient(base_url=settings.binance_rest_base_url)
        # Using a dummy redis client for now in worker, will be injected properly later
        import redis.asyncio as redis
        self.redis_client = redis.Redis.from_url(settings.redis_url)
        self.backfill_service = BackfillService(self.rest_client)
        self.gap_repair_service = GapRepairService(self.rest_client, self.redis_client)
        self.validator = CandleValidator(
            allowed_exchanges=["binance_testnet"],
            allowed_symbols=settings.market_symbols,
            allowed_timeframes=settings.market_timeframes
        )
        self.indicator_engine = IndicatorEngine()
        self.strategy_engine = StrategyEngine()
        
        # Dependency Injection (To be improved later)
        self.ai_client = FakeAIReviewerClient()
        self.reviewer_service = ReviewerService(self.ai_client)
        
        self.ws_manager: BinanceWebSocketManager | None = None
        self._stop_event = asyncio.Event()
        
        # Liveness & Readiness states
        self.is_alive = True
        self.is_ready = False

    async def _handle_ws_message(self, data: dict[str, Any]) -> None:
        if data.get("e") != "kline":
            return
            
        try:
            dto = CandleMapper.from_binance_ws(data)
            
            val_result = self.validator.validate(dto)
            if not val_result.is_valid:
                if val_result.code == "NOT_CLOSED":
                    return
                logger.warning(f"Invalid candle received: {val_result.code} - {val_result.warnings}")
                return
                
            if val_result.candle is None:
                return
                
            async with async_session_maker() as session:
                repo = CandleRepository(session)
                await repo.upsert_closed_candle(val_result.candle)
                await session.commit()
                
                candles = await repo.get_candles(
                    exchange=dto.exchange,
                    symbol=dto.symbol,
                    timeframe=dto.timeframe,
                    limit=100
                )
                
            snapshot = self.indicator_engine.calculate(candles, dto.timeframe)
            if snapshot:
                # Save snapshot with idempotency and revision tracking
                async with async_session_maker() as session:
                    snapshot_repo = SnapshotRepository(session)
                    saved_snapshot, is_new_revision = await snapshot_repo.save_snapshot_if_changed(snapshot)
                    await session.commit()
                
                # If there are gaps, trigger immediate gap repair request
                if "DATA_GAP_UNRESOLVED" in snapshot.data_quality_flags:
                    from app.market_data.gap_detector import GapDetector
                    gaps = GapDetector.find_missing_ranges(candles, dto.timeframe)
                    async with async_session_maker() as session:
                        await self.gap_repair_service.record_gaps(
                            session, dto.exchange, dto.symbol, dto.timeframe, gaps
                        )
                
                logger.info(f"Signal Generated: {snapshot.symbol} {snapshot.timeframe} | Close: {snapshot.close} | RSI: {snapshot.rsi14} | EMA50: {snapshot.ema50} | Ready: {snapshot.warmup_complete} | New Revision: {is_new_revision}")
                
                if is_new_revision:
                    if saved_snapshot is None:
                        logger.error("Snapshot is None despite new revision")
                        return
                        
                    # Execute deterministic strategy
                    # TODO: Inject real PositionContext from Portfolio state
                    position = PositionContext(is_open=False)
                    candidate_dto = self.strategy_engine.evaluate(
                        snapshot=saved_snapshot,
                        position=position,
                        evaluation_time=datetime.now(UTC)
                    )
                    
                    async with async_session_maker() as session:
                        candidate_repo = CandidateRepository(session)
                        saved_candidate, is_new_candidate = await candidate_repo.save_candidate_if_changed(candidate_dto)
                        await session.commit()
                        
                    logger.info(f"Candidate Evaluated: {candidate_dto.action} | Confidence: {candidate_dto.confidence} | New: {is_new_candidate}")
                    
                    if is_new_candidate and saved_candidate is not None:
                        # Invoke AI Reviewer
                        review_outcome, ai_output = await self.reviewer_service.review(candidate_dto)
                        
                        if ai_output:
                            async with async_session_maker() as session:
                                review_repo = AIReviewRepository(session)
                                saved_review, is_new_review = await review_repo.save_review_if_changed(
                                    candidate=candidate_dto,
                                    output=ai_output,
                                    prompt_version="1.0",
                                    schema_version="1.0",
                                    model="fake-model",
                                    model_config_hash="fake-hash"
                                )
                                await session.commit()
                                
                        logger.info(f"AI Review Outcome: {review_outcome} | Output: {ai_output}")
                
        except Exception as e:
            logger.exception(f"Error handling WS message: {e}")

    async def _run_backfill(self) -> None:
        logger.info("Starting initial backfill...")
        async with async_session_maker() as session:
            for symbol in settings.market_symbols:
                for timeframe in settings.market_timeframes:
                    await self.backfill_service.backfill_symbol(
                        session=session,
                        exchange="binance_testnet",
                        symbol=symbol,
                        timeframe=timeframe,
                        required_candles=60
                    )
        logger.info("Backfill complete.")

    def stop(self, signum: int, frame: object) -> None:
        logger.info(f"Received shutdown signal {signum}. Stopping worker...")
        self._stop_event.set()
        if self.ws_manager:
            asyncio.create_task(self.ws_manager.close())

    async def _gap_repair_loop(self) -> None:
        """Periodic sweep for gap repairs."""
        while not self._stop_event.is_set():
            try:
                async with async_session_maker() as session:
                    await self.gap_repair_service.process_pending_requests(session)
            except Exception as e:
                logger.error(f"Error in gap repair loop: {e}")
            
            # Sleep with interruption
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=60.0)
            except TimeoutError:
                pass

    async def _heartbeat_loop(self) -> None:
        """Periodic heartbeat and readiness updater."""
        while not self._stop_event.is_set():
            # Update readiness based on WS status and backfill
            ws_ok = self.ws_manager is not None and self.ws_manager.is_running
            # Additional checks could be added here (DB reachability, etc.)
            self.is_ready = ws_ok
            logger.debug(f"Heartbeat | Alive: {self.is_alive} | Ready: {self.is_ready}")
            
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=10.0)
            except TimeoutError:
                pass

    async def _ws_loop(self) -> None:
        self.ws_manager = BinanceWebSocketManager(
            base_url=settings.binance_ws_stream_base_url,
            symbols=settings.market_symbols,
            timeframes=settings.market_timeframes,
            message_handler=self._handle_ws_message
        )
        logger.info("Starting WebSocket manager...")
        await self.ws_manager.connect_and_run()

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        if sys.platform != "win32":
            loop.add_signal_handler(signal.SIGINT, lambda: self.stop(signal.SIGINT, None))
            loop.add_signal_handler(signal.SIGTERM, lambda: self.stop(signal.SIGTERM, None))

        try:
            await self._run_backfill()
            
            async with asyncio.TaskGroup() as tg:
                tg.create_task(self._ws_loop())
                tg.create_task(self._gap_repair_loop())
                tg.create_task(self._heartbeat_loop())
                tg.create_task(self._wait_for_stop())
                
        except Exception as e:
            logger.exception(f"Worker crashed: {e}")
        finally:
            logger.info("Worker shutting down...")
            self.is_alive = False
            self.is_ready = False
            await self.rest_client.close()
            await self.redis_client.aclose()

    async def _wait_for_stop(self) -> None:
        await self._stop_event.wait()
        logger.info("Stop event set, waiting for shutdown sequence...")

if __name__ == "__main__":
    worker = MarketDataWorker()
    asyncio.run(worker.run())
