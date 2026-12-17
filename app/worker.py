"""
Background Market Data & Deterministic Signal -> AI Review -> Risk -> TradeProposal Worker.

Consumes closed Binance Testnet WebSocket klines, persists candles and indicator snapshots,
evaluates deterministic StrategyEngine rules against real open DB positions, invokes
OpenAIReviewerClient (or fail-closed FailClosedNoKeyReviewerClient when unconfigured),
and routes confirmed entries through ApplicationRiskService to create TradeProposals
and AuditEvents for operator approval.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import signal
import sys
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.client import (
    AIReviewerClient,
    FailClosedNoKeyReviewerClient,
    OpenAIReviewerClient,
)
from app.ai.review_repository import AIReviewRepository
from app.ai.reviewer_service import ReviewerService
from app.ai.schemas import AIReviewerOutput
from app.config.settings import Settings, settings
from app.core.metrics import get_default_metrics
from app.db.session import async_session_maker
from app.demo.simulator import SYMBOL_PROFILES
from app.indicators.engine import IndicatorEngine
from app.market_data.backfill_service import BackfillService
from app.market_data.binance_rest import BinanceRestClient
from app.market_data.binance_ws import BinanceWebSocketManager
from app.market_data.candle_mapper import CandleMapper
from app.market_data.candle_repository import CandleRepository
from app.market_data.candle_validator import CandleValidator
from app.market_data.gap_repair_service import GapRepairService
from app.market_data.snapshot_repository import SnapshotRepository
from app.models.ai import AIReview
from app.models.bot import BotState, KillSwitchState
from app.models.market import MarketSnapshot
from app.models.order import Position
from app.models.risk import ExchangeRuleSnapshot, MarketExecutionContext, PortfolioSnapshot
from app.models.system import AuditEvent
from app.notifications.webhooks import WebhookNotifier, get_webhook_notifier
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext
from app.risk.services import ApplicationRiskService, DailyRiskTracker
from app.strategy.candidate_repository import CandidateRepository
from app.strategy.engine import StrategyEngine
from app.strategy.schemas import (
    AIReviewVerdict,
    PositionContext,
    ReviewOutcome,
    StrategyCandidateDTO,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("worker")

_PLACEHOLDER_OPENAI_KEYS = {
    "",
    "sk-your_openai_api_key_here",
    "your_openai_api_key_here",
}


def build_production_ai_client(cfg: Settings | None = None) -> AIReviewerClient:
    """
    Instantiate the live OpenAIReviewerClient when a real OPENAI_API_KEY is configured,
    otherwise return FailClosedNoKeyReviewerClient (ABSTAIN / HOLD) — never FakeAIReviewerClient.
    """
    active_cfg = cfg or settings
    raw_key = active_cfg.openai_api_key.get_secret_value().strip()
    if raw_key and raw_key not in _PLACEHOLDER_OPENAI_KEYS and not raw_key.startswith("sk-your_"):
        return OpenAIReviewerClient(api_key=raw_key, model=active_cfg.openai_model)
    return FailClosedNoKeyReviewerClient()


class MarketDataWorker:
    def __init__(
        self,
        cfg: Settings | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        ai_client: AIReviewerClient | None = None,
        notifier: WebhookNotifier | None = None,
    ) -> None:
        self.cfg = cfg or settings
        self.session_factory = session_factory or async_session_maker
        self.rest_client = BinanceRestClient(base_url=self.cfg.binance_rest_base_url)

        import redis.asyncio as redis

        self.redis_client = redis.Redis.from_url(self.cfg.redis_url)
        self.backfill_service = BackfillService(self.rest_client)
        self.gap_repair_service = GapRepairService(self.rest_client, self.redis_client)
        self.validator = CandleValidator(
            allowed_exchanges=["binance_testnet"],
            allowed_symbols=self.cfg.market_symbols,
            allowed_timeframes=self.cfg.market_timeframes,
        )
        self.indicator_engine = IndicatorEngine()
        self.strategy_engine = StrategyEngine()
        self.risk_engine = RiskEngine(
            max_risk_per_trade_pct=Decimal(str(self.cfg.risk_per_trade_pct)),
            max_daily_loss_pct=Decimal(str(self.cfg.max_daily_loss_pct)),
            max_total_drawdown_pct=Decimal(str(self.cfg.max_total_drawdown_pct)),
            stop_atr_multiplier=Decimal(str(self.cfg.stop_atr_multiplier)),
            target_reward_risk_ratio=Decimal(str(self.cfg.target_reward_risk_ratio)),
        )

        self.ai_client: AIReviewerClient = ai_client or build_production_ai_client(self.cfg)
        self.reviewer_service = ReviewerService(
            self.ai_client,
            confidence_threshold=self.cfg.ai_minimum_confidence,
        )
        self.notifier = notifier or get_webhook_notifier()

        self.ws_manager: BinanceWebSocketManager | None = None
        self._stop_event = asyncio.Event()

        # Liveness & Readiness states
        self.is_alive = True
        self.is_ready = False

    async def _load_position_context(self, session: AsyncSession, symbol: str) -> PositionContext:
        """Read real open position context from PostgreSQL for the given symbol."""
        open_pos = (
            await session.execute(
                select(Position)
                .where(Position.symbol == symbol.upper(), Position.status == "OPEN")
                .order_by(desc(Position.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if open_pos is None:
            return PositionContext(is_open=False)
        return PositionContext(
            is_open=True,
            entry_price=Decimal(str(open_pos.entry_price)),
            quantity=Decimal(str(open_pos.quantity)),
            side=str(open_pos.side),
        )

    async def _route_confirmed_signal_to_risk(
        self,
        saved_snapshot: MarketSnapshot,
        candidate_dto: StrategyCandidateDTO,
        saved_review: AIReview,
        ai_output: AIReviewerOutput,
    ) -> None:
        """
        Invoke ApplicationRiskService after a confirmed AIReview to size and persist
        a PENDING_APPROVAL TradeProposal plus AuditEvent.
        """
        symbol = str(saved_snapshot.symbol).upper()
        metrics = get_default_metrics()

        async with self.session_factory() as session:
            ks_state = (await session.execute(select(KillSwitchState).limit(1))).scalar_one_or_none()
            if ks_state is not None and bool(ks_state.active):
                logger.warning("Skipping proposal generation for %s: Kill Switch is active", symbol)
                metrics.increment_counter("btb_risk_rejections_total", tags={"symbol": symbol})
                return

            bot_state = (await session.execute(select(BotState).limit(1))).scalar_one_or_none()
            if bot_state is None:
                bot_state = BotState(paused=False)
                session.add(bot_state)
                await session.flush()

            portfolio = (
                await session.execute(
                    select(PortfolioSnapshot).order_by(desc(PortfolioSnapshot.captured_at)).limit(1)
                )
            ).scalar_one_or_none()
            if portfolio is None:
                eq = Decimal(str(self.cfg.demo_initial_equity))
                portfolio = PortfolioSnapshot(
                    account_reference="binance_testnet_main",
                    starting_equity=eq,
                    current_equity=eq,
                    peak_equity=eq,
                    realized_pnl=Decimal("0"),
                    unrealized_pnl=Decimal("0"),
                )
                session.add(portfolio)
                await session.flush()

            exchange_rules = (
                await session.execute(
                    select(ExchangeRuleSnapshot)
                    .where(ExchangeRuleSnapshot.symbol == symbol)
                    .order_by(desc(ExchangeRuleSnapshot.captured_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
            if exchange_rules is None:
                profile = SYMBOL_PROFILES.get(symbol)
                exchange_rules = ExchangeRuleSnapshot(
                    exchange=str(saved_snapshot.exchange),
                    symbol=symbol,
                    tradable_status="TRADING",
                    limit_quantity_step=profile.qty_step if profile else Decimal("0.0001"),
                    minimum_quantity=profile.min_qty if profile else Decimal("0.0001"),
                    maximum_quantity=Decimal("100000"),
                    minimum_notional=profile.min_notional if profile else Decimal("10.00"),
                )
                session.add(exchange_rules)
                await session.flush()

            daily_tracker = DailyRiskTracker(session)
            daily_state = await daily_tracker.get_or_create_daily_state(
                account_reference=str(portfolio.account_reference),
                exchange=str(exchange_rules.exchange),
            )

            atr_val = saved_snapshot.atr14 or max(saved_snapshot.close * Decimal("0.01"), Decimal("0.01"))
            ctx_payload = {
                "close": str(saved_snapshot.close),
                "atr14": str(atr_val),
                "ema20": str(saved_snapshot.ema20) if saved_snapshot.ema20 is not None else None,
                "ema50": str(saved_snapshot.ema50) if saved_snapshot.ema50 is not None else None,
                "rsi14": str(saved_snapshot.rsi14) if saved_snapshot.rsi14 is not None else None,
            }
            ctx_hash = hashlib.sha256(
                f"{symbol}:{saved_snapshot.candle_close_time.isoformat()}:{saved_snapshot.close}:{atr_val}".encode()
            ).hexdigest()
            market_context = MarketExecutionContext(payload=ctx_payload, context_hash=ctx_hash)
            session.add(market_context)
            await session.flush()

            reviewed_context = ReviewedSignalContext(
                candidate=candidate_dto,
                ai_output=ai_output,
                portfolio=portfolio,
                exchange_rules=exchange_rules,
                daily_state=daily_state,
                bot_state=bot_state,
                market_context=market_context,
                reviewed_signal_id=saved_review.id,
            )

            risk_service = ApplicationRiskService(session, self.risk_engine)
            decision = await risk_service.process_signal(reviewed_context)

            if decision.outcome == "ELIGIBLE":
                session.add(
                    AuditEvent(
                        action="PROPOSAL_CREATED",
                        user_id="MARKET_WORKER",
                        details={
                            "symbol": symbol,
                            "timeframe": saved_snapshot.timeframe,
                            "candidate_id": str(candidate_dto.id),
                            "review_id": str(saved_review.id),
                            "risk_decision_id": str(decision.id),
                            "ai_confidence": ai_output.confidence,
                        },
                    )
                )
                metrics.increment_counter("btb_proposals_created_total", tags={"symbol": symbol})
                self.notifier.dispatch_background(
                    event_type="PROPOSAL_CREATED",
                    title=f"New Trade Proposal: {symbol}",
                    message=(
                        f"Pending operator approval for {symbol} ({saved_snapshot.timeframe}) "
                        f"@ {saved_snapshot.close} (AI confidence {ai_output.confidence:.2f})"
                    ),
                    severity="INFO",
                    metadata={
                        "symbol": symbol,
                        "timeframe": saved_snapshot.timeframe,
                        "close": str(saved_snapshot.close),
                    },
                )
            else:
                session.add(
                    AuditEvent(
                        action="RISK_SIGNAL_REJECTED",
                        user_id="MARKET_WORKER",
                        details={
                            "symbol": symbol,
                            "candidate_id": str(candidate_dto.id),
                            "reason": decision.rejection_reason,
                        },
                    )
                )
                metrics.increment_counter("btb_risk_rejections_total", tags={"symbol": symbol})

            await session.commit()
            logger.info(
                "Risk Engine outcome for %s: %s (reason=%s)",
                symbol,
                decision.outcome,
                decision.rejection_reason,
            )

    async def _handle_ws_message(self, data: dict[str, Any]) -> None:
        if data.get("e") != "kline":
            return

        metrics = get_default_metrics()
        try:
            dto = CandleMapper.from_binance_ws(data)

            val_result = self.validator.validate(dto)
            if not val_result.is_valid:
                if val_result.code == "NOT_CLOSED":
                    return
                logger.warning("Invalid candle received: %s - %s", val_result.code, val_result.warnings)
                return

            if val_result.candle is None:
                return

            metrics.increment_counter(
                "btb_candles_processed_total",
                tags={"symbol": dto.symbol, "timeframe": dto.timeframe},
            )

            async with self.session_factory() as session:
                repo = CandleRepository(session)
                await repo.upsert_closed_candle(val_result.candle)
                await session.commit()

                candles = await repo.get_candles(
                    exchange=dto.exchange,
                    symbol=dto.symbol,
                    timeframe=dto.timeframe,
                    limit=100,
                )

            snapshot = self.indicator_engine.calculate(candles, dto.timeframe)
            if snapshot is None:
                return

            async with self.session_factory() as session:
                snapshot_repo = SnapshotRepository(session)
                saved_snapshot, is_new_revision = await snapshot_repo.save_snapshot_if_changed(snapshot)
                await session.commit()

            if "DATA_GAP_UNRESOLVED" in snapshot.data_quality_flags:
                from app.market_data.gap_detector import GapDetector

                gaps = GapDetector.find_missing_ranges(candles, dto.timeframe)
                async with self.session_factory() as session:
                    await self.gap_repair_service.record_gaps(
                        session, dto.exchange, dto.symbol, dto.timeframe, gaps
                    )

            logger.info(
                "Signal Generated: %s %s | Close: %s | RSI: %s | EMA50: %s | Ready: %s | New Revision: %s",
                snapshot.symbol,
                snapshot.timeframe,
                snapshot.close,
                snapshot.rsi14,
                snapshot.ema50,
                snapshot.warmup_complete,
                is_new_revision,
            )

            if not is_new_revision:
                return

            if saved_snapshot is None:
                logger.error("Snapshot is None despite new revision")
                return

            async with self.session_factory() as session:
                position = await self._load_position_context(session, dto.symbol)

            candidate_dto = self.strategy_engine.evaluate(
                snapshot=saved_snapshot,
                position=position,
                evaluation_time=datetime.now(UTC),
            )
            metrics.increment_counter(
                "btb_signals_generated_total",
                tags={"symbol": dto.symbol, "action": candidate_dto.action.value},
            )

            async with self.session_factory() as session:
                candidate_repo = CandidateRepository(session)
                saved_candidate, is_new_candidate = await candidate_repo.save_candidate_if_changed(candidate_dto)
                await session.commit()

            logger.info(
                "Candidate Evaluated: %s | Confidence: %s | New: %s",
                candidate_dto.action,
                candidate_dto.confidence,
                is_new_candidate,
            )

            if not (is_new_candidate and saved_candidate is not None):
                return

            indicator_context = {
                "symbol": saved_snapshot.symbol,
                "timeframe": saved_snapshot.timeframe,
                "close": saved_snapshot.close,
                "ema20": saved_snapshot.ema20,
                "ema50": saved_snapshot.ema50,
                "rsi14": saved_snapshot.rsi14,
                "atr14": saved_snapshot.atr14,
                "volume": saved_snapshot.volume,
                "volume_sma20": saved_snapshot.volume_sma20,
            }
            review_outcome, ai_output = await self.reviewer_service.review(
                candidate_dto,
                indicator_context=indicator_context,
            )

            saved_review: AIReview | None = None
            if ai_output is not None:
                model_name = str(getattr(self.ai_client, "model", "unknown"))
                model_cfg_hash = hashlib.sha256(
                    f"{model_name}:{self.cfg.ai_minimum_confidence}".encode()
                ).hexdigest()
                async with self.session_factory() as session:
                    review_repo = AIReviewRepository(session)
                    saved_review, _ = await review_repo.save_review_if_changed(
                        candidate=candidate_dto,
                        output=ai_output,
                        prompt_version="1.1",
                        schema_version="1.0",
                        model=model_name,
                        model_config_hash=model_cfg_hash,
                    )
                    await session.commit()

            logger.info("AI Review Outcome: %s | Output: %s", review_outcome, ai_output)

            if (
                review_outcome == ReviewOutcome.PASSED
                and ai_output is not None
                and saved_review is not None
                and ai_output.verdict == AIReviewVerdict.CONFIRM
                and ai_output.confidence >= self.cfg.ai_minimum_confidence
            ):
                await self._route_confirmed_signal_to_risk(
                    saved_snapshot=saved_snapshot,
                    candidate_dto=candidate_dto,
                    saved_review=saved_review,
                    ai_output=ai_output,
                )

        except Exception as exc:
            logger.exception("Error handling WS message: %s", exc)

    async def _run_backfill(self) -> None:
        logger.info("Starting initial backfill...")
        async with self.session_factory() as session:
            for symbol in self.cfg.market_symbols:
                for timeframe in self.cfg.market_timeframes:
                    await self.backfill_service.backfill_symbol(
                        session=session,
                        exchange="binance_testnet",
                        symbol=symbol,
                        timeframe=timeframe,
                        required_candles=60,
                    )
        logger.info("Backfill complete.")

    def stop(self, signum: int, frame: object) -> None:
        _ = frame
        logger.info("Received shutdown signal %s. Stopping worker...", signum)
        self._stop_event.set()
        if self.ws_manager:
            asyncio.create_task(self.ws_manager.close())

    async def _gap_repair_loop(self) -> None:
        """Periodic sweep for gap repairs."""
        while not self._stop_event.is_set():
            try:
                async with self.session_factory() as session:
                    await self.gap_repair_service.process_pending_requests(session)
            except Exception as exc:
                logger.error("Error in gap repair loop: %s", exc)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=60.0)
            except TimeoutError:
                pass

    async def _heartbeat_loop(self) -> None:
        """Periodic heartbeat and readiness updater."""
        while not self._stop_event.is_set():
            ws_ok = self.ws_manager is not None and self.ws_manager.is_running
            self.is_ready = ws_ok
            logger.debug("Heartbeat | Alive: %s | Ready: %s", self.is_alive, self.is_ready)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=10.0)
            except TimeoutError:
                pass

    async def _ws_loop(self) -> None:
        self.ws_manager = BinanceWebSocketManager(
            base_url=self.cfg.binance_ws_stream_base_url,
            symbols=self.cfg.market_symbols,
            timeframes=self.cfg.market_timeframes,
            message_handler=self._handle_ws_message,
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

        except Exception as exc:
            logger.exception("Worker crashed: %s", exc)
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
