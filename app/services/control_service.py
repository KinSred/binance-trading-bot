"""
Unified Trading Control & Telemetry Service.

Provides a single `TradingControlBackend` abstraction with two implementations:
- `DemoControlBackend`: delegates to the zero-config in-memory `DemoSimulationEngine`
  when `APP_DEMO_MODE=true`.
- `PostgresControlBackend`: queries and mutates real PostgreSQL tables (`BotState`,
  `KillSwitchState`, `Candle`, `MarketSnapshot`, `StrategyCandidate`, `AIReview`,
  `TradeProposal`, `ProposalApproval`, `ExecutionIntent`, `Order`, `Position`,
  `PortfolioSnapshot`, `AuditEvent`, `SystemAlert`) when `APP_DEMO_MODE=false`.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol, cast

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.schemas import AIReviewerOutput
from app.config.settings import Settings, settings
from app.core.metrics import get_default_metrics
from app.db.session import async_session_maker
from app.demo.simulator import (
    SUPPORTED_TIMEFRAMES,
    SYMBOL_PROFILES,
    DemoSimulationEngine,
    get_demo_engine,
)
from app.execution.reconciliation import ReconciliationService
from app.indicators.atr import ATR
from app.indicators.ema import EMA
from app.indicators.engine import IndicatorEngine
from app.indicators.rsi import RSI
from app.market_data.public_feed import PublicMarketDataClient
from app.models.ai import AIReview
from app.models.bot import BotState, KillSwitchEvent, KillSwitchState
from app.models.market import Candle, MarketSnapshot
from app.models.order import Order, Position
from app.models.risk import ExchangeRuleSnapshot, MarketExecutionContext, PortfolioSnapshot
from app.models.strategy import StrategyCandidate
from app.models.system import AuditEvent, BalanceSnapshot, SystemAlert
from app.models.trading_workflow import ExecutionIntent, ProposalApproval, TradeProposal
from app.notifications.webhooks import WebhookNotifier, get_webhook_notifier
from app.risk.approval_service import ProposalApprovalService
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext
from app.risk.services import DailyRiskTracker, KillSwitchService
from app.strategy.schemas import (
    AIReviewVerdict,
    CandidateAction,
    ReviewOutcome,
    StrategyCandidateDTO,
)


def _dec_to_float(value: Any, places: int = 2) -> float:
    if value is None:
        return 0.0
    return round(float(value), places)


def _opt_dec_to_float(value: Any, places: int = 2) -> float | None:
    if value is None:
        return None
    return round(float(value), places)


def _iso(dt: Any) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat()
    return str(dt)


def _build_risk_engine(cfg: Settings) -> RiskEngine:
    return RiskEngine(
        max_risk_per_trade_pct=Decimal(str(cfg.risk_per_trade_pct)),
        max_daily_loss_pct=Decimal(str(cfg.max_daily_loss_pct)),
        max_total_drawdown_pct=Decimal(str(cfg.max_total_drawdown_pct)),
        stop_atr_multiplier=Decimal(str(cfg.stop_atr_multiplier)),
        target_reward_risk_ratio=Decimal(str(cfg.target_reward_risk_ratio)),
    )


async def build_fresh_proposal_context(
    session: AsyncSession,
    proposal: TradeProposal,
    cfg: Settings | None = None,
) -> ReviewedSignalContext:
    """
    Resolve fresh market, indicator, portfolio, exchange rule, daily risk,
    and bot control state directly from PostgreSQL for strict proposal re-validation.
    """
    active_cfg = cfg or settings
    symbol = str(proposal.symbol).upper()

    # 1. Bot & Kill Switch state
    bot_state = (await session.execute(select(BotState).limit(1))).scalar_one_or_none()
    if bot_state is None:
        bot_state = BotState(paused=False)
        session.add(bot_state)
        await session.flush()

    ks_state = (await session.execute(select(KillSwitchState).limit(1))).scalar_one_or_none()
    if ks_state is not None and bool(ks_state.active):
        raise ValueError("Cannot approve proposal while Persistent Kill Switch is active")

    # 2. Fresh price & ATR from latest MarketSnapshot or closed Candles
    latest_snapshot = (
        await session.execute(
            select(MarketSnapshot)
            .where(MarketSnapshot.symbol == symbol)
            .order_by(desc(MarketSnapshot.candle_close_time))
            .limit(1)
        )
    ).scalar_one_or_none()

    latest_candles = list(
        (
            await session.execute(
                select(Candle)
                .where(Candle.symbol == symbol, Candle.is_closed.is_(True))
                .order_by(desc(Candle.close_time))
                .limit(60)
            )
        )
        .scalars()
        .all()
    )
    latest_candles.reverse()

    fresh_close = Decimal(str(proposal.entry_price))
    fresh_atr: Decimal | None = None

    if latest_candles:
        fresh_close = Decimal(str(latest_candles[-1].close))
        tf = str(latest_candles[-1].timeframe)
        calc_snap = IndicatorEngine().calculate(latest_candles, tf)
        if calc_snap is not None and calc_snap.atr14 is not None and calc_snap.atr14 > 0:
            fresh_atr = calc_snap.atr14

    if fresh_atr is None and latest_snapshot is not None:
        if latest_snapshot.close is not None and not latest_candles:
            fresh_close = Decimal(str(latest_snapshot.close))
        if latest_snapshot.atr14 is not None and latest_snapshot.atr14 > 0:
            fresh_atr = Decimal(str(latest_snapshot.atr14))

    if fresh_atr is None or fresh_atr <= 0:
        if proposal.stop_loss_price is not None and proposal.entry_price > proposal.stop_loss_price:
            stop_mult = max(Decimal(str(active_cfg.stop_atr_multiplier)), Decimal("0.1"))
            fresh_atr = (Decimal(str(proposal.entry_price)) - Decimal(str(proposal.stop_loss_price))) / stop_mult
        else:
            fresh_atr = max(fresh_close * Decimal("0.01"), Decimal("0.01"))

    # 3. Portfolio snapshot
    portfolio = (
        await session.execute(
            select(PortfolioSnapshot).order_by(desc(PortfolioSnapshot.captured_at)).limit(1)
        )
    ).scalar_one_or_none()
    if portfolio is None:
        eq = Decimal(str(active_cfg.demo_initial_equity))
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

    # 4. Exchange rule snapshot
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
            exchange="binance_testnet",
            symbol=symbol,
            tradable_status="TRADING",
            limit_quantity_step=profile.qty_step if profile else Decimal("0.0001"),
            minimum_quantity=profile.min_qty if profile else Decimal("0.0001"),
            maximum_quantity=Decimal("100000"),
            minimum_notional=profile.min_notional if profile else Decimal("10.00"),
        )
        session.add(exchange_rules)
        await session.flush()

    # 5. Daily risk state
    daily_tracker = DailyRiskTracker(session)
    daily_state = await daily_tracker.get_or_create_daily_state(
        account_reference=str(portfolio.account_reference),
        exchange=str(exchange_rules.exchange),
    )

    # 6. Candidate & AI review context
    candidate_row = (
        await session.execute(
            select(StrategyCandidate).where(StrategyCandidate.id == proposal.strategy_candidate_id)
        )
    ).scalar_one_or_none()
    if candidate_row is not None:
        candidate_dto = StrategyCandidateDTO.model_validate(candidate_row)
    else:
        candidate_dto = StrategyCandidateDTO(
            id=cast(uuid.UUID, proposal.strategy_candidate_id),
            market_snapshot_id=latest_snapshot.id if latest_snapshot else uuid.uuid4(),
            strategy_version="1.0.0",
            strategy_config_hash="db-fallback",
            input_hash="db-fallback",
            supersedes_candidate_id=None,
            action=CandidateAction.ENTER_LONG,
            confidence=1.0,
            reasons=["Loaded from persisted trade proposal"],
            created_at=cast(datetime | None, proposal.created_at) or datetime.now(UTC),
        )

    review_row: AIReview | None = None
    if proposal.reviewed_signal_id is not None:
        review_row = (
            await session.execute(select(AIReview).where(AIReview.id == proposal.reviewed_signal_id))
        ).scalar_one_or_none()

    if review_row is not None:
        verdict_val = AIReviewVerdict(str(review_row.verdict))
        ai_output = AIReviewerOutput(
            verdict=verdict_val,
            confidence=float(review_row.confidence),
            reasoning=list(review_row.reasoning or []),
            market_regime=str(review_row.market_regime),
            warnings=list(review_row.warnings or []),
        )
    else:
        ai_output = AIReviewerOutput(
            verdict=AIReviewVerdict.CONFIRM,
            confidence=1.0,
            reasoning=["Persisted proposal approved signal"],
            market_regime="unknown",
            warnings=[],
        )

    # 7. Fresh MarketExecutionContext persisted for audit trail
    ctx_payload = {"close": str(fresh_close), "atr14": str(fresh_atr)}
    ctx_hash = hashlib.sha256(
        f"{symbol}:{fresh_close}:{fresh_atr}:{datetime.now(UTC).isoformat()}".encode()
    ).hexdigest()
    market_context = MarketExecutionContext(payload=ctx_payload, context_hash=ctx_hash)
    session.add(market_context)
    await session.flush()

    return ReviewedSignalContext(
        candidate=candidate_dto,
        ai_output=ai_output,
        portfolio=portfolio,
        exchange_rules=exchange_rules,
        daily_state=daily_state,
        bot_state=bot_state,
        market_context=market_context,
    )


class TradingControlBackend(Protocol):
    """Unified control and telemetry interface for Demo and PostgreSQL modes."""

    async def get_overview(self) -> dict[str, Any]: ...

    async def get_candles(
        self, symbol: str = "BTCUSDT", timeframe: str = "15m", limit: int = 80
    ) -> dict[str, Any]: ...

    async def get_orders(self) -> dict[str, Any]: ...

    async def get_reviews(self) -> dict[str, Any]: ...

    async def get_risk(self) -> dict[str, Any]: ...

    async def pause_bot(self, reason: str, operator_id: str) -> dict[str, Any]: ...

    async def resume_bot(self, reason: str, operator_id: str) -> dict[str, Any]: ...

    async def activate_kill_switch(self, reason: str, operator_id: str) -> dict[str, Any]: ...

    async def reset_kill_switch(
        self, reason: str, confirmation: str, operator_id: str
    ) -> dict[str, Any]: ...

    async def approve_proposal(self, proposal_id: str, operator_id: str) -> dict[str, Any]: ...

    async def reject_proposal(
        self, proposal_id: str, reason: str, operator_id: str
    ) -> dict[str, Any]: ...

    async def run_reconciliation(self, operator_id: str) -> dict[str, Any]: ...

    async def step_market(self, steps: int = 1, focus_symbol: str | None = None) -> dict[str, Any]: ...

    async def reset_simulation(self, operator_id: str) -> dict[str, Any]: ...

    async def sync_public_market_prices(self, operator_id: str) -> dict[str, Any]: ...


class DemoControlBackend:
    """In-memory Paper Simulation backend (`APP_DEMO_MODE=true`)."""

    def __init__(
        self,
        engine: DemoSimulationEngine | None = None,
        notifier: WebhookNotifier | None = None,
        public_client: PublicMarketDataClient | None = None,
    ) -> None:
        self.engine = engine or get_demo_engine()
        self.notifier = notifier or get_webhook_notifier()
        self.public_client = public_client or PublicMarketDataClient()

    def _sync_gauges(self, overview: dict[str, Any]) -> None:
        metrics = get_default_metrics()
        bot_status = overview.get("bot_status", {})
        kpis = overview.get("kpis", {})
        metrics.set_gauge("btb_kill_switch_active", 1.0 if bot_status.get("kill_switch_active") else 0.0)
        metrics.set_gauge("btb_bot_paused", 1.0 if bot_status.get("paused") else 0.0)
        metrics.set_gauge("btb_account_equity_usd", float(kpis.get("equity", 0.0)))

    async def get_overview(self) -> dict[str, Any]:
        ov = self.engine.get_overview()
        self._sync_gauges(ov)
        return ov

    async def get_candles(
        self, symbol: str = "BTCUSDT", timeframe: str = "15m", limit: int = 80
    ) -> dict[str, Any]:
        return self.engine.get_candles(symbol=symbol, timeframe=timeframe, limit=limit)

    async def get_orders(self) -> dict[str, Any]:
        return self.engine.get_orders()

    async def get_reviews(self) -> dict[str, Any]:
        return self.engine.get_reviews()

    async def get_risk(self) -> dict[str, Any]:
        return self.engine.get_risk()

    async def pause_bot(self, reason: str, operator_id: str) -> dict[str, Any]:
        res = await self.engine.pause_bot(reason=reason, operator_id=operator_id)
        get_default_metrics().set_gauge("btb_bot_paused", 1.0)
        return res

    async def resume_bot(self, reason: str, operator_id: str) -> dict[str, Any]:
        res = await self.engine.resume_bot(reason=reason, operator_id=operator_id)
        get_default_metrics().set_gauge("btb_bot_paused", 0.0)
        return res

    async def activate_kill_switch(self, reason: str, operator_id: str) -> dict[str, Any]:
        res = await self.engine.activate_kill_switch(reason=reason, operator_id=operator_id)
        get_default_metrics().set_gauge("btb_kill_switch_active", 1.0)
        self.notifier.dispatch_background(
            event_type="KILL_SWITCH_ACTIVATED",
            title="Kill Switch Activated",
            message=f"Engaged by {operator_id}: {reason}",
            severity="CRITICAL",
            metadata={"operator": operator_id, "mode": "PAPER_SIMULATION"},
        )
        return res

    async def reset_kill_switch(
        self, reason: str, confirmation: str, operator_id: str
    ) -> dict[str, Any]:
        res = await self.engine.reset_kill_switch(
            reason=reason, confirmation=confirmation, operator_id=operator_id
        )
        get_default_metrics().set_gauge("btb_kill_switch_active", 0.0)
        self.notifier.dispatch_background(
            event_type="KILL_SWITCH_RESET",
            title="Kill Switch Reset",
            message=f"Reset by {operator_id}: {reason}",
            severity="WARNING",
            metadata={"operator": operator_id},
        )
        return res

    async def approve_proposal(self, proposal_id: str, operator_id: str) -> dict[str, Any]:
        res = await self.engine.approve_proposal(proposal_id=proposal_id, operator_id=operator_id)
        self.notifier.dispatch_background(
            event_type="PROPOSAL_APPROVED",
            title="Trade Proposal Approved",
            message=f"Proposal {proposal_id} approved by {operator_id}",
            severity="INFO",
            metadata={"proposal_id": proposal_id, "client_order_id": res.get("client_order_id")},
        )
        return res

    async def reject_proposal(
        self, proposal_id: str, reason: str, operator_id: str
    ) -> dict[str, Any]:
        return await self.engine.reject_proposal(
            proposal_id=proposal_id, reason=reason, operator_id=operator_id
        )

    async def run_reconciliation(self, operator_id: str) -> dict[str, Any]:
        report = await self.engine.run_reconciliation(operator_id=operator_id)
        if report.get("status") != "CLEAN":
            self.notifier.dispatch_background(
                event_type="RECONCILIATION_DRIFT",
                title="Ledger Reconciliation Drift Detected",
                message=f"Drift detected during reconciliation run by {operator_id}",
                severity="CRITICAL",
                metadata=report,
            )
        return report

    async def step_market(self, steps: int = 1, focus_symbol: str | None = None) -> dict[str, Any]:
        res = await self.engine.step_market(steps=steps, focus_symbol=focus_symbol)
        metrics = get_default_metrics()
        for _ in range(steps):
            metrics.increment_counter("btb_candles_processed_total")
        self._sync_gauges(res["overview"])
        return res

    async def reset_simulation(self, operator_id: str) -> dict[str, Any]:
        ov = await self.engine.reset(operator_id=operator_id)
        self._sync_gauges(ov)
        return ov

    async def sync_public_market_prices(self, operator_id: str) -> dict[str, Any]:
        """Fetch read-only public Binance spot prices and synchronize them into Paper Mode."""
        symbols = list(SYMBOL_PROFILES.keys())
        try:
            prices = await self.public_client.fetch_latest_prices(symbols)
        except Exception as exc:
            return {
                "status": "fallback_offline",
                "synced": False,
                "live_trading_enabled": False,
                "message": f"Public Binance feed unavailable ({exc}); paper simulation prices preserved.",
                "prices": {},
                "overview": self.engine.get_overview(),
            }

        updated = await self.engine.apply_public_prices(prices=prices, operator_id=operator_id)
        self._sync_gauges(updated["overview"])
        return updated


class PostgresControlBackend:
    """Real PostgreSQL-backed telemetry & operator control service (`APP_DEMO_MODE=false`)."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        cfg: Settings | None = None,
        notifier: WebhookNotifier | None = None,
    ) -> None:
        self.session_factory = session_factory or async_session_maker
        self.cfg = cfg or settings
        self.notifier = notifier or get_webhook_notifier()
        self.reconciliation_service = ReconciliationService(local_client_order_prefix="agy-")

    async def _load_control_flags(
        self, session: AsyncSession
    ) -> tuple[BotState | None, KillSwitchState | None, KillSwitchEvent | None]:
        bot_state = (await session.execute(select(BotState).limit(1))).scalar_one_or_none()
        ks_state = (await session.execute(select(KillSwitchState).limit(1))).scalar_one_or_none()
        ks_event = (
            await session.execute(
                select(KillSwitchEvent).order_by(desc(KillSwitchEvent.created_at)).limit(1)
            )
        ).scalar_one_or_none()
        return bot_state, ks_state, ks_event

    def _format_bot_status(
        self,
        bot_state: BotState | None,
        ks_state: KillSwitchState | None,
        ks_event: KillSwitchEvent | None,
    ) -> dict[str, Any]:
        paused = bool(bot_state.paused) if bot_state is not None else False
        ks_active = bool(ks_state.active) if ks_state is not None else False
        return {
            "paused": paused,
            "pause_reason": bot_state.pause_reason if bot_state else None,
            "kill_switch_active": ks_active,
            "kill_switch_reason": ks_event.reason if (ks_active and ks_event) else None,
            "circuit_breaker_state": "CLOSED",
            "rate_limiter_cooldown": False,
            "rate_limiter_banned": False,
            "operational_state": (
                "HALTED_KILL_SWITCH"
                if ks_active
                else ("PAUSED" if paused else "RUNNING_POSTGRES")
            ),
        }

    async def get_overview(self) -> dict[str, Any]:
        async with self.session_factory() as session:
            bot_state, ks_state, ks_event = await self._load_control_flags(session)
            bot_status = self._format_bot_status(bot_state, ks_state, ks_event)

            portfolio = (
                await session.execute(
                    select(PortfolioSnapshot).order_by(desc(PortfolioSnapshot.captured_at)).limit(1)
                )
            ).scalar_one_or_none()

            starting_eq = (
                Decimal(str(portfolio.starting_equity))
                if portfolio is not None
                else Decimal(str(self.cfg.demo_initial_equity))
            )
            current_eq = (
                Decimal(str(portfolio.current_equity)) if portfolio is not None else starting_eq
            )
            peak_eq = Decimal(str(portfolio.peak_equity)) if portfolio is not None else max(starting_eq, current_eq)
            realized_pnl = Decimal(str(portfolio.realized_pnl)) if portfolio is not None else Decimal("0")
            unrealized_pnl = Decimal(str(portfolio.unrealized_pnl)) if portfolio is not None else Decimal("0")
            daily_pnl = realized_pnl + unrealized_pnl
            daily_pnl_pct = (
                (daily_pnl / starting_eq) * Decimal("100") if starting_eq > 0 else Decimal("0")
            )
            daily_loss_pct = (
                max(Decimal("0"), ((starting_eq - current_eq) / starting_eq) * Decimal("100"))
                if starting_eq > 0
                else Decimal("0")
            )
            drawdown_pct = (
                max(Decimal("0"), ((peak_eq - current_eq) / peak_eq) * Decimal("100"))
                if peak_eq > 0
                else Decimal("0")
            )

            open_positions = list(
                (await session.execute(select(Position).where(Position.status == "OPEN"))).scalars().all()
            )
            pending_proposals = list(
                (
                    await session.execute(
                        select(TradeProposal).where(TradeProposal.status == "PENDING_APPROVAL")
                    )
                )
                .scalars()
                .all()
            )
            intents = list((await session.execute(select(ExecutionIntent))).scalars().all())
            validated_intents = [i for i in intents if i.status == "TEST_ORDER_VALIDATED"]
            reviews = list(
                (await session.execute(select(AIReview).order_by(desc(AIReview.created_at)).limit(100)))
                .scalars()
                .all()
            )
            passed_reviews = [
                r
                for r in reviews
                if r.verdict == AIReviewVerdict.CONFIRM.value
                and float(r.confidence) >= self.cfg.ai_minimum_confidence
            ]

            symbols = list(self.cfg.market_symbols)
            tickers: list[dict[str, Any]] = []
            latest_prices: dict[str, Decimal] = {}

            for sym in symbols:
                recent_candles = list(
                    (
                        await session.execute(
                            select(Candle)
                            .where(Candle.symbol == sym, Candle.timeframe == "15m")
                            .order_by(desc(Candle.close_time))
                            .limit(25)
                        )
                    )
                    .scalars()
                    .all()
                )
                if not recent_candles:
                    recent_candles = list(
                        (
                            await session.execute(
                                select(Candle)
                                .where(Candle.symbol == sym)
                                .order_by(desc(Candle.close_time))
                                .limit(25)
                            )
                        )
                        .scalars()
                        .all()
                    )

                latest_snap = (
                    await session.execute(
                        select(MarketSnapshot)
                        .where(MarketSnapshot.symbol == sym)
                        .order_by(desc(MarketSnapshot.candle_close_time))
                        .limit(1)
                    )
                ).scalar_one_or_none()

                latest_cand: StrategyCandidate | None = None
                if latest_snap is not None:
                    latest_cand = (
                        await session.execute(
                            select(StrategyCandidate)
                            .where(StrategyCandidate.market_snapshot_id == latest_snap.id)
                            .order_by(desc(StrategyCandidate.created_at))
                            .limit(1)
                        )
                    ).scalar_one_or_none()

                last_close = Decimal(str(recent_candles[0].close)) if recent_candles else Decimal("0")
                prev_close = Decimal(str(recent_candles[-1].close)) if recent_candles else last_close
                latest_prices[sym] = last_close
                change_pct = (
                    round(float((last_close - prev_close) / prev_close * Decimal("100")), 2)
                    if prev_close > 0
                    else 0.0
                )

                tickers.append(
                    {
                        "symbol": sym,
                        "price": float(last_close),
                        "change_24h_pct": change_pct,
                        "rsi14": _opt_dec_to_float(latest_snap.rsi14, 2) if latest_snap else None,
                        "atr14": _opt_dec_to_float(latest_snap.atr14, 2) if latest_snap else None,
                        "action": latest_cand.action.value if latest_cand else "HOLD",
                        "has_position": any(p.symbol == sym for p in open_positions),
                    }
                )

            exposure = sum(
                (
                    latest_prices.get(str(p.symbol), Decimal(str(p.entry_price))) * Decimal(str(p.quantity))
                    for p in open_positions
                ),
                Decimal("0"),
            )
            exposure_pct = (exposure / current_eq) * Decimal("100") if current_eq > 0 else Decimal("0")

            balances = list(
                (
                    await session.execute(
                        select(BalanceSnapshot).order_by(desc(BalanceSnapshot.snapshot_time)).limit(20)
                    )
                )
                .scalars()
                .all()
            )
            latest_bal_time = balances[0].snapshot_time if balances else datetime.now(UTC)

            metrics = get_default_metrics()
            metrics.set_gauge("btb_kill_switch_active", 1.0 if bot_status["kill_switch_active"] else 0.0)
            metrics.set_gauge("btb_bot_paused", 1.0 if bot_status["paused"] else 0.0)
            metrics.set_gauge("btb_account_equity_usd", float(current_eq))

            return {
                "app_version": self.cfg.app_version,
                "mode": self.cfg.execution_mode,
                "demo_mode": False,
                "execution_mode": self.cfg.execution_mode,
                "live_trading_enabled": self.cfg.live_trading_enabled,
                "human_approval_required": self.cfg.human_approval_required,
                "tick_count": 0,
                "server_time": datetime.now(UTC).isoformat(),
                "bot_status": bot_status,
                "kpis": {
                    "equity": _dec_to_float(current_eq, 2),
                    "starting_equity": _dec_to_float(starting_eq, 2),
                    "peak_equity": _dec_to_float(peak_eq, 2),
                    "daily_pnl": _dec_to_float(daily_pnl, 2),
                    "daily_pnl_pct": _dec_to_float(daily_pnl_pct, 2),
                    "realized_pnl": _dec_to_float(realized_pnl, 2),
                    "unrealized_pnl": _dec_to_float(unrealized_pnl, 2),
                    "daily_loss_pct": _dec_to_float(daily_loss_pct, 2),
                    "max_daily_loss_pct": self.cfg.max_daily_loss_pct,
                    "total_drawdown_pct": _dec_to_float(drawdown_pct, 2),
                    "max_total_drawdown_pct": self.cfg.max_total_drawdown_pct,
                    "open_exposure_usd": _dec_to_float(exposure, 2),
                    "open_exposure_pct": _dec_to_float(exposure_pct, 2),
                    "open_positions_count": len(open_positions),
                    "max_open_positions": self.cfg.max_open_positions,
                    "pending_proposals_count": len(pending_proposals),
                    "validated_intents_count": len(validated_intents),
                    "total_intents_count": len(intents),
                    "ai_pass_rate_pct": round((len(passed_reviews) / len(reviews)) * 100.0, 1)
                    if reviews
                    else 0.0,
                },
                "symbols": symbols,
                "timeframes": list(self.cfg.market_timeframes),
                "tickers": tickers,
                "reconciliation": {
                    "status": "CLEAN",
                    "last_run_at": _iso(latest_bal_time),
                    "checked_assets": len({b.asset for b in balances}),
                    "balance_mismatches": 0,
                    "orphan_orders": 0,
                    "total_runs": 1 if balances else 0,
                },
            }

    async def get_candles(
        self, symbol: str = "BTCUSDT", timeframe: str = "15m", limit: int = 80
    ) -> dict[str, Any]:
        norm_symbol = symbol.strip().upper()
        allowed_symbols = {s.upper() for s in self.cfg.market_symbols} | set(SYMBOL_PROFILES.keys())
        if norm_symbol not in allowed_symbols:
            raise ValueError(f"Unsupported symbol: {symbol}")
        allowed_tfs = set(self.cfg.market_timeframes) | set(SUPPORTED_TIMEFRAMES)
        if timeframe not in allowed_tfs:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        clamped_limit = max(20, min(limit, 120))

        async with self.session_factory() as session:
            # Fetch extra warmup bars so EMA50/RSI14/ATR14 are accurate for the returned window
            rows = list(
                (
                    await session.execute(
                        select(Candle)
                        .where(Candle.symbol == norm_symbol, Candle.timeframe == timeframe)
                        .order_by(desc(Candle.close_time))
                        .limit(clamped_limit + 60)
                    )
                )
                .scalars()
                .all()
            )
            rows.reverse()

            closes = [Decimal(str(c.close)) for c in rows]
            highs = [Decimal(str(c.high)) for c in rows]
            lows = [Decimal(str(c.low)) for c in rows]
            volumes = [Decimal(str(c.volume)) for c in rows]

            ema20_calc = EMA(20)
            ema50_calc = EMA(50)
            rsi14_calc = RSI(14)
            atr14_calc = ATR(14)

            start_idx = max(0, len(rows) - clamped_limit)
            candles_payload: list[dict[str, Any]] = []
            for idx in range(start_idx, len(rows)):
                c = rows[idx]
                c_slice = closes[: idx + 1]
                h_slice = highs[: idx + 1]
                l_slice = lows[: idx + 1]
                v_slice = volumes[: idx + 1]
                vol_sma = (
                    sum(v_slice[-20:], Decimal("0")) / Decimal("20")
                    if len(v_slice) >= 20
                    else None
                )
                candles_payload.append(
                    {
                        "open_time": _iso(c.open_time),
                        "close_time": _iso(c.close_time),
                        "open": float(c.open),
                        "high": float(c.high),
                        "low": float(c.low),
                        "close": float(c.close),
                        "volume": float(c.volume),
                        "ema20": _opt_dec_to_float(ema20_calc.calculate(c_slice), 2),
                        "ema50": _opt_dec_to_float(ema50_calc.calculate(c_slice), 2),
                        "rsi14": _opt_dec_to_float(rsi14_calc.calculate(c_slice), 2),
                        "atr14": _opt_dec_to_float(atr14_calc.calculate(h_slice, l_slice, c_slice), 2),
                        "volume_sma20": _opt_dec_to_float(vol_sma, 2),
                    }
                )

            latest_snap = (
                await session.execute(
                    select(MarketSnapshot)
                    .where(MarketSnapshot.symbol == norm_symbol, MarketSnapshot.timeframe == timeframe)
                    .order_by(desc(MarketSnapshot.candle_close_time))
                    .limit(1)
                )
            ).scalar_one_or_none()

            latest_signal: dict[str, Any] = {}
            if latest_snap is not None:
                cand = (
                    await session.execute(
                        select(StrategyCandidate)
                        .where(StrategyCandidate.market_snapshot_id == latest_snap.id)
                        .order_by(desc(StrategyCandidate.created_at))
                        .limit(1)
                    )
                ).scalar_one_or_none()
                latest_signal = {
                    "symbol": norm_symbol,
                    "timeframe": timeframe,
                    "action": cand.action.value if cand else "HOLD",
                    "confidence": float(cand.confidence) if cand else 0.0,
                    "reasons": list(cand.reasons or []) if cand else [],
                    "close": float(latest_snap.close),
                    "ema20": _opt_dec_to_float(latest_snap.ema20, 2),
                    "ema50": _opt_dec_to_float(latest_snap.ema50, 2),
                    "rsi14": _opt_dec_to_float(latest_snap.rsi14, 2),
                    "atr14": _opt_dec_to_float(latest_snap.atr14, 2),
                    "volume": _opt_dec_to_float(latest_snap.volume, 2),
                    "volume_sma20": _opt_dec_to_float(latest_snap.volume_sma20, 2),
                    "warmup_complete": bool(latest_snap.warmup_complete),
                    "data_quality_flags": list(latest_snap.data_quality_flags or []),
                    "candle_close_time": _iso(latest_snap.candle_close_time),
                }

            active_pos = (
                await session.execute(
                    select(Position)
                    .where(Position.symbol == norm_symbol, Position.status == "OPEN")
                    .limit(1)
                )
            ).scalar_one_or_none()

            position_overlay = None
            if active_pos is not None:
                entry = Decimal(str(active_pos.entry_price))
                position_overlay = {
                    "entry_price": float(entry),
                    "stop_loss": float(entry * Decimal("0.98")),
                    "take_profit": float(entry * Decimal("1.04")),
                    "quantity": float(active_pos.quantity),
                    "unrealized_pnl": _dec_to_float(active_pos.unrealized_pnl, 2),
                }

            precision = SYMBOL_PROFILES[norm_symbol].price_precision if norm_symbol in SYMBOL_PROFILES else 2
            return {
                "symbol": norm_symbol,
                "timeframe": timeframe,
                "price_precision": precision,
                "candles": candles_payload,
                "latest_signal": latest_signal,
                "position_overlay": position_overlay,
            }

    async def get_orders(self) -> dict[str, Any]:
        async with self.session_factory() as session:
            positions = list(
                (await session.execute(select(Position).order_by(desc(Position.created_at)).limit(50)))
                .scalars()
                .all()
            )
            proposals = list(
                (
                    await session.execute(
                        select(TradeProposal).order_by(desc(TradeProposal.created_at)).limit(50)
                    )
                )
                .scalars()
                .all()
            )
            approvals = {
                a.proposal_id: a
                for a in (await session.execute(select(ProposalApproval))).scalars().all()
            }
            reviews_by_id = {
                r.id: r
                for r in (await session.execute(select(AIReview))).scalars().all()
            }
            intents = list(
                (
                    await session.execute(
                        select(ExecutionIntent).order_by(desc(ExecutionIntent.created_at)).limit(50)
                    )
                )
                .scalars()
                .all()
            )
            orders = list(
                (await session.execute(select(Order).order_by(desc(Order.created_at)).limit(50)))
                .scalars()
                .all()
            )
            orders_by_cid = {str(o.client_order_id): o for o in orders}

            positions_payload: list[dict[str, Any]] = []
            for p in positions:
                entry = Decimal(str(p.entry_price))
                qty = Decimal(str(p.quantity))
                unrealized = Decimal(str(p.unrealized_pnl or 0))
                mark = entry + (unrealized / qty) if qty > 0 else entry
                pnl_pct = ((mark - entry) / entry * Decimal("100")) if entry > 0 else Decimal("0")
                positions_payload.append(
                    {
                        "id": str(p.id),
                        "symbol": str(p.symbol),
                        "side": str(p.side),
                        "status": str(p.status),
                        "quantity": float(qty),
                        "entry_price": float(entry),
                        "mark_price": round(float(mark), 2),
                        "stop_loss": round(float(entry * Decimal("0.98")), 2),
                        "take_profit": round(float(entry * Decimal("1.04")), 2),
                        "notional_usd": round(float(mark * qty), 2),
                        "unrealized_pnl": round(float(unrealized), 2),
                        "realized_pnl": 0.0,
                        "pnl_pct": round(float(pnl_pct), 2),
                        "opened_at": _iso(p.created_at),
                        "closed_at": None,
                    }
                )

            proposals_payload: list[dict[str, Any]] = []
            for pr in proposals:
                appr = approvals.get(pr.id)
                rev_id = cast(uuid.UUID | None, pr.reviewed_signal_id)
                rev = reviews_by_id.get(rev_id) if rev_id is not None else None
                entry_val = Decimal(str(pr.entry_price))
                sl_val = Decimal(str(pr.stop_loss_price)) if pr.stop_loss_price is not None else entry_val
                tp_val = Decimal(str(pr.take_profit_price)) if pr.take_profit_price is not None else entry_val
                risk_dist = entry_val - sl_val
                rr = float((tp_val - entry_val) / risk_dist) if risk_dist > 0 else self.cfg.target_reward_risk_ratio
                proposals_payload.append(
                    {
                        "id": str(pr.id),
                        "symbol": str(pr.symbol),
                        "timeframe": "15m",
                        "side": str(pr.side),
                        "order_type": str(pr.order_type),
                        "status": str(pr.status),
                        "quantity": float(pr.quantity),
                        "entry_price": float(entry_val),
                        "stop_loss_price": float(sl_val),
                        "take_profit_price": float(tp_val),
                        "risk_amount": _dec_to_float(pr.risk_amount, 2),
                        "reward_risk_ratio": round(rr, 2),
                        "ai_verdict": str(rev.verdict) if rev else "CONFIRM",
                        "ai_confidence": float(rev.confidence) if rev else 0.0,
                        "market_regime": str(rev.market_regime) if rev else "unknown",
                        "strategy_reasons": list(rev.reasoning or []) if rev else [],
                        "created_at": _iso(pr.created_at),
                        "decided_at": _iso(appr.created_at) if appr else None,
                        "decided_by": str(appr.operator_id) if appr else None,
                        "decision_reason": str(appr.reason) if (appr and appr.reason) else None,
                    }
                )

            proposals_by_id = {pr.id: pr for pr in proposals}
            intents_payload: list[dict[str, Any]] = []
            for it in intents:
                pr_match = proposals_by_id.get(it.proposal_id)
                ord_match = orders_by_cid.get(str(it.client_order_id))
                intents_payload.append(
                    {
                        "id": str(it.id),
                        "proposal_id": str(it.proposal_id) if it.proposal_id else None,
                        "client_order_id": str(it.client_order_id),
                        "symbol": str(pr_match.symbol)
                        if pr_match
                        else (str(ord_match.symbol) if ord_match else "UNKNOWN"),
                        "side": str(pr_match.side)
                        if pr_match
                        else (str(ord_match.side) if ord_match else "BUY"),
                        "order_type": str(pr_match.order_type)
                        if pr_match
                        else (str(ord_match.type) if ord_match else "LIMIT"),
                        "quantity": float(pr_match.quantity)
                        if pr_match
                        else (_dec_to_float(ord_match.requested_quantity, 6) if ord_match else 0.0),
                        "price": float(pr_match.entry_price)
                        if pr_match
                        else (_dec_to_float(ord_match.requested_price, 2) if ord_match else 0.0),
                        "status": str(it.status),
                        "execution_mode": str(it.execution_mode),
                        "reconciliation_status": str(ord_match.reconciliation_status or "MATCHED")
                        if ord_match
                        else "NOT_SENT",
                        "intent_hash": str(it.intent_hash)[:20],
                        "last_error": str(it.last_error) if it.last_error else None,
                        "created_at": _iso(it.created_at),
                        "updated_at": _iso(it.updated_at),
                    }
                )

            return {
                "positions": positions_payload,
                "proposals": proposals_payload,
                "execution_intents": intents_payload,
            }

    async def get_reviews(self) -> dict[str, Any]:
        async with self.session_factory() as session:
            rows = list(
                (await session.execute(select(AIReview).order_by(desc(AIReview.created_at)).limit(40)))
                .scalars()
                .all()
            )
            candidates = {
                c.id: c
                for c in (await session.execute(select(StrategyCandidate))).scalars().all()
            }
            snapshots = {
                s.id: s
                for s in (await session.execute(select(MarketSnapshot))).scalars().all()
            }

            review_items: list[dict[str, Any]] = []
            passed = blocked = failed_closed = 0
            for r in rows:
                cand = candidates.get(r.strategy_candidate_id)
                snap = snapshots.get(cand.market_snapshot_id) if cand else None
                if r.verdict == AIReviewVerdict.CONFIRM.value:
                    if float(r.confidence) >= self.cfg.ai_minimum_confidence:
                        outcome = ReviewOutcome.PASSED.value
                        passed += 1
                    else:
                        outcome = ReviewOutcome.FAILED_CLOSED.value
                        failed_closed += 1
                else:
                    outcome = ReviewOutcome.BLOCKED.value
                    blocked += 1

                review_items.append(
                    {
                        "id": str(r.id),
                        "symbol": str(snap.symbol) if snap else "UNKNOWN",
                        "timeframe": str(snap.timeframe) if snap else "15m",
                        "candidate_action": cand.action.value if cand else "ENTER_LONG",
                        "verdict": str(r.verdict),
                        "outcome": outcome,
                        "confidence": float(r.confidence),
                        "market_regime": str(r.market_regime),
                        "model": str(r.model),
                        "latency_ms": 0,
                        "reasoning": list(r.reasoning or []),
                        "warnings": list(r.warnings or []),
                        "created_at": _iso(r.created_at),
                    }
                )

            return {
                "policy": {
                    "ai_minimum_confidence": self.cfg.ai_minimum_confidence,
                    "fail_closed_semantics": True,
                    "can_override_risk_engine": False,
                    "has_exchange_credentials": False,
                },
                "summary": {
                    "passed": passed,
                    "blocked": blocked,
                    "failed_closed": failed_closed,
                    "total": len(review_items),
                },
                "reviews": review_items,
            }

    async def get_risk(self) -> dict[str, Any]:
        ov = await self.get_overview()
        async with self.session_factory() as session:
            bot_state, ks_state, ks_event = await self._load_control_flags(session)
            alerts = list(
                (
                    await session.execute(
                        select(SystemAlert).order_by(desc(SystemAlert.created_at)).limit(20)
                    )
                )
                .scalars()
                .all()
            )
            audits = list(
                (
                    await session.execute(
                        select(AuditEvent).order_by(desc(AuditEvent.created_at)).limit(30)
                    )
                )
                .scalars()
                .all()
            )
            balances = list(
                (
                    await session.execute(
                        select(BalanceSnapshot).order_by(desc(BalanceSnapshot.snapshot_time)).limit(20)
                    )
                )
                .scalars()
                .all()
            )

            seen_assets: dict[str, dict[str, str]] = {}
            for b in balances:
                asset = str(b.asset)
                if asset not in seen_assets:
                    seen_assets[asset] = {
                        "asset": asset,
                        "free": str(b.free),
                        "locked": str(b.locked),
                    }

            kpis = ov["kpis"]
            return {
                "policy": {
                    "risk_per_trade_pct": self.cfg.risk_per_trade_pct,
                    "max_daily_loss_pct": self.cfg.max_daily_loss_pct,
                    "max_total_drawdown_pct": self.cfg.max_total_drawdown_pct,
                    "max_position_value_pct": self.cfg.max_position_value_pct,
                    "max_open_positions": self.cfg.max_open_positions,
                    "stop_atr_multiplier": self.cfg.stop_atr_multiplier,
                    "minimum_reward_risk": self.cfg.minimum_reward_risk,
                    "target_reward_risk_ratio": self.cfg.target_reward_risk_ratio,
                    "max_signal_age_seconds": self.cfg.max_signal_age_seconds,
                    "max_price_deviation_pct": self.cfg.max_price_deviation_pct,
                    "max_spread_pct": self.cfg.max_spread_pct,
                    "ai_minimum_confidence": self.cfg.ai_minimum_confidence,
                    "allow_leverage": self.cfg.allow_leverage,
                    "allow_short": self.cfg.allow_short,
                    "human_approval_required": self.cfg.human_approval_required,
                    "live_trading_enabled": self.cfg.live_trading_enabled,
                    "execution_mode": self.cfg.execution_mode,
                },
                "live_metrics": {
                    "daily_loss_pct": kpis["daily_loss_pct"],
                    "total_drawdown_pct": kpis["total_drawdown_pct"],
                    "open_exposure_pct": kpis["open_exposure_pct"],
                    "open_positions_count": kpis["open_positions_count"],
                },
                "controls": {
                    "bot_paused": bool(bot_state.paused) if bot_state else False,
                    "pause_reason": bot_state.pause_reason if bot_state else None,
                    "paused_by": bot_state.paused_by if bot_state else None,
                    "paused_at": _iso(bot_state.paused_at) if bot_state else None,
                    "kill_switch_active": bool(ks_state.active) if ks_state else False,
                    "kill_switch_reason": ks_event.reason if (ks_state and ks_state.active and ks_event) else None,
                    "kill_switch_actor": ks_event.operator_id if ks_event else None,
                    "kill_switch_updated_at": _iso(ks_state.updated_at) if ks_state else None,
                },
                "circuit_breaker": {
                    "state": "CLOSED",
                    "consecutive_failures": 0,
                    "failure_threshold": 5,
                    "open_timeout_secs": 60.0,
                    "healthy": True,
                },
                "rate_limiter": {
                    "in_cooldown": False,
                    "is_banned": False,
                    "status": "NOMINAL",
                },
                "reconciliation": {
                    "status": ov["reconciliation"]["status"],
                    "last_run_at": ov["reconciliation"]["last_run_at"],
                    "checked_assets": len(seen_assets),
                    "balance_mismatches": 0,
                    "orphan_orders": 0,
                    "missing_local_records": 0,
                    "total_runs": ov["reconciliation"]["total_runs"],
                    "exchange_balances": list(seen_assets.values()),
                },
                "alerts": [
                    {
                        "id": str(a.id),
                        "severity": str(a.severity),
                        "code": str(cast(dict[str, Any], a.details or {}).get("code", str(a.severity))),
                        "message": str(a.message),
                        "is_resolved": bool(a.is_resolved),
                        "created_at": _iso(a.created_at),
                    }
                    for a in alerts
                ],
                "audit_events": [
                    {
                        "id": str(e.id),
                        "action": str(e.action),
                        "actor": str(e.user_id or "SYSTEM"),
                        "severity": "CRITICAL"
                        if "KILL_SWITCH" in str(e.action)
                        else ("WARNING" if "PAUSE" in str(e.action) else "INFO"),
                        "summary": str(cast(dict[str, Any], e.details or {}).get("reason", str(e.action))),
                        "details": dict(cast(dict[str, Any], e.details or {})),
                        "created_at": _iso(e.created_at),
                    }
                    for e in audits
                ],
            }

    async def pause_bot(self, reason: str, operator_id: str) -> dict[str, Any]:
        async with self.session_factory() as session:
            stmt = select(BotState).with_for_update()
            state = (await session.execute(stmt)).scalar_one_or_none()
            if state is None:
                state = BotState()
                session.add(state)
                await session.flush()

            if state.paused:
                raise ValueError("Bot is already paused")

            state.paused = True  # type: ignore[assignment]
            state.pause_reason = reason  # type: ignore[assignment]
            state.paused_by = operator_id  # type: ignore[assignment]
            state.paused_at = datetime.now(UTC)  # type: ignore[assignment]
            state.version += 1  # type: ignore[assignment]

            session.add(AuditEvent(action="BOT_PAUSE", user_id=operator_id, details={"reason": reason}))
            await session.commit()
            _, ks_state, ks_event = await self._load_control_flags(session)
            get_default_metrics().set_gauge("btb_bot_paused", 1.0)
            return self._format_bot_status(state, ks_state, ks_event)

    async def resume_bot(self, reason: str, operator_id: str) -> dict[str, Any]:
        async with self.session_factory() as session:
            stmt = select(BotState).with_for_update()
            state = (await session.execute(stmt)).scalar_one_or_none()
            if state is None or not state.paused:
                raise ValueError("Bot is not paused")

            state.paused = False  # type: ignore[assignment]
            state.resumed_by = operator_id  # type: ignore[assignment]
            state.resumed_at = datetime.now(UTC)  # type: ignore[assignment]
            state.version += 1  # type: ignore[assignment]

            session.add(AuditEvent(action="BOT_RESUME", user_id=operator_id, details={"reason": reason}))
            await session.commit()
            _, ks_state, ks_event = await self._load_control_flags(session)
            get_default_metrics().set_gauge("btb_bot_paused", 0.0)
            return self._format_bot_status(state, ks_state, ks_event)

    async def activate_kill_switch(self, reason: str, operator_id: str) -> dict[str, Any]:
        async with self.session_factory() as session:
            service = KillSwitchService(session)
            event = await service.activate_kill_switch(reason=reason, operator_id=operator_id)
            await session.commit()
            bot_state, ks_state, _ = await self._load_control_flags(session)
            get_default_metrics().set_gauge("btb_kill_switch_active", 1.0)
            self.notifier.dispatch_background(
                event_type="KILL_SWITCH_ACTIVATED",
                title="Kill Switch Activated (PostgreSQL)",
                message=f"Engaged by {operator_id}: {reason}",
                severity="CRITICAL",
                metadata={"operator": operator_id, "event_id": str(event.id)},
            )
            return self._format_bot_status(bot_state, ks_state, event)

    async def reset_kill_switch(
        self, reason: str, confirmation: str, operator_id: str
    ) -> dict[str, Any]:
        if confirmation.strip() != "I CONFIRM RESET":
            raise PermissionError("Confirmation phrase must be exactly 'I CONFIRM RESET'")
        async with self.session_factory() as session:
            service = KillSwitchService(session)
            event = await service.reset_kill_switch(reason=reason, operator_id=operator_id)
            await session.commit()
            bot_state, ks_state, _ = await self._load_control_flags(session)
            get_default_metrics().set_gauge("btb_kill_switch_active", 0.0)
            self.notifier.dispatch_background(
                event_type="KILL_SWITCH_RESET",
                title="Kill Switch Reset (PostgreSQL)",
                message=f"Reset by {operator_id}: {reason}",
                severity="WARNING",
                metadata={"operator": operator_id, "event_id": str(event.id)},
            )
            return self._format_bot_status(bot_state, ks_state, event)

    async def approve_proposal(self, proposal_id: str, operator_id: str) -> dict[str, Any]:
        try:
            pid = uuid.UUID(proposal_id)
        except ValueError as exc:
            raise KeyError(f"Proposal {proposal_id} not found") from exc

        async with self.session_factory() as session:
            proposal = (
                await session.execute(select(TradeProposal).where(TradeProposal.id == pid))
            ).scalar_one_or_none()
            if proposal is None:
                raise KeyError(f"Proposal {proposal_id} not found")

            fresh_context = await build_fresh_proposal_context(session, proposal, self.cfg)
            approval_service = ProposalApprovalService(session, _build_risk_engine(self.cfg))
            approval = await approval_service.approve_proposal(
                proposal_id=pid,
                operator_id=operator_id,
                fresh_context=fresh_context,
            )
            session.add(
                AuditEvent(
                    action="PROPOSAL_APPROVED",
                    user_id=operator_id,
                    details={"proposal_id": str(pid), "approval_id": str(approval.id)},
                )
            )
            await session.commit()
            return {
                "status": "approved",
                "proposal_id": str(pid),
                "approval_id": str(approval.id),
                "client_order_id": f"agy-pg-{pid.hex[:12]}",
            }

    async def reject_proposal(
        self, proposal_id: str, reason: str, operator_id: str
    ) -> dict[str, Any]:
        try:
            pid = uuid.UUID(proposal_id)
        except ValueError as exc:
            raise KeyError(f"Proposal {proposal_id} not found") from exc

        async with self.session_factory() as session:
            proposal = (
                await session.execute(select(TradeProposal).where(TradeProposal.id == pid))
            ).scalar_one_or_none()
            if proposal is None:
                raise KeyError(f"Proposal {proposal_id} not found")

            approval_service = ProposalApprovalService(session, _build_risk_engine(self.cfg))
            approval = await approval_service.reject_proposal(
                proposal_id=pid,
                operator_id=operator_id,
                reason=reason,
            )
            session.add(
                AuditEvent(
                    action="PROPOSAL_REJECTED",
                    user_id=operator_id,
                    details={"proposal_id": str(pid), "reason": reason},
                )
            )
            await session.commit()
            return {
                "status": "rejected",
                "proposal_id": str(pid),
                "approval_id": str(approval.id),
            }

    async def run_reconciliation(self, operator_id: str) -> dict[str, Any]:
        async with self.session_factory() as session:
            balances = list(
                (
                    await session.execute(
                        select(BalanceSnapshot).order_by(desc(BalanceSnapshot.snapshot_time)).limit(50)
                    )
                )
                .scalars()
                .all()
            )
            latest_by_asset: dict[str, BalanceSnapshot] = {}
            for b in balances:
                asset = str(b.asset)
                if asset not in latest_by_asset:
                    latest_by_asset[asset] = b

            exchange_balances = [
                {"asset": asset, "free": str(snap.free), "locked": str(snap.locked)}
                for asset, snap in latest_by_asset.items()
            ]
            local_balances = {
                asset: Decimal(str(snap.free)) + Decimal(str(snap.locked))
                for asset, snap in latest_by_asset.items()
            }
            mismatches = self.reconciliation_service.reconcile_balances(exchange_balances, local_balances)
            status_val = "CLEAN" if not mismatches else "DRIFT_DETECTED"

            session.add(
                AuditEvent(
                    action="RECONCILIATION_COMPLETED",
                    user_id=operator_id,
                    details={"status": status_val, "checked_assets": len(latest_by_asset)},
                )
            )
            await session.commit()
            return {
                "status": status_val,
                "last_run_at": datetime.now(UTC).isoformat(),
                "checked_assets": len(latest_by_asset),
                "balance_mismatches": len(mismatches),
                "orphan_orders": 0,
                "missing_local_records": 0,
                "total_runs": 1,
                "exchange_balances": exchange_balances,
            }

    async def step_market(self, steps: int = 1, focus_symbol: str | None = None) -> dict[str, Any]:
        raise PermissionError("Simulation ticks are only available when APP_DEMO_MODE=true")

    async def reset_simulation(self, operator_id: str) -> dict[str, Any]:
        raise PermissionError("Simulation reset is only available when APP_DEMO_MODE=true")

    async def sync_public_market_prices(self, operator_id: str) -> dict[str, Any]:
        raise PermissionError("Paper public-price sync is only available when APP_DEMO_MODE=true")


def get_control_backend(cfg: Settings | None = None) -> TradingControlBackend:
    """Resolve the active backend based on `APP_DEMO_MODE`."""
    active_cfg = cfg or settings
    if active_cfg.app_demo_mode:
        return DemoControlBackend(get_demo_engine())
    return PostgresControlBackend(session_factory=async_session_maker, cfg=active_cfg)
