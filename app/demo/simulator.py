"""
Zero-config paper trading & monitoring simulation engine.

Runs the real IndicatorEngine, StrategyEngine, RiskEngine, CircuitBreaker,
BinanceRateLimiter, and ReconciliationService over deterministic simulated
BTCUSDT / ETHUSDT / SOLUSDT candles without requiring PostgreSQL, Redis,
or live Binance/OpenAI credentials.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import random
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Any, cast

from app.ai.schemas import AIReviewerOutput
from app.config.settings import Settings, get_settings
from app.core.circuit_breaker import CircuitBreaker, CircuitState
from app.execution.rate_limiter import BinanceRateLimiter
from app.execution.reconciliation import ReconciliationService
from app.indicators.atr import ATR
from app.indicators.ema import EMA
from app.indicators.engine import IndicatorEngine
from app.indicators.rsi import RSI
from app.market_data.interval import get_interval_start, parse_timeframe_to_timedelta
from app.models.bot import BotState, DailyRiskState
from app.models.market import Candle, MarketSnapshot
from app.models.risk import ExchangeRuleSnapshot, MarketExecutionContext, PortfolioSnapshot
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext
from app.strategy.engine import StrategyEngine
from app.strategy.schemas import AIReviewVerdict, CandidateAction, PositionContext, ReviewOutcome


class _MonotonicClock:
    def now(self) -> float:
        import time

        return time.monotonic()


@dataclass(frozen=True)
class SymbolProfile:
    symbol: str
    base_asset: str
    quote_asset: str
    base_price: Decimal
    volatility: float
    base_volume: float
    price_precision: int
    qty_step: Decimal
    min_qty: Decimal
    min_notional: Decimal
    seed_offset: int


SYMBOL_PROFILES: dict[str, SymbolProfile] = {
    "BTCUSDT": SymbolProfile(
        symbol="BTCUSDT",
        base_asset="BTC",
        quote_asset="USDT",
        base_price=Decimal("94250.00"),
        volatility=0.0042,
        base_volume=185.0,
        price_precision=2,
        qty_step=Decimal("0.0001"),
        min_qty=Decimal("0.0001"),
        min_notional=Decimal("10.00"),
        seed_offset=101,
    ),
    "ETHUSDT": SymbolProfile(
        symbol="ETHUSDT",
        base_asset="ETH",
        quote_asset="USDT",
        base_price=Decimal("3320.00"),
        volatility=0.0054,
        base_volume=2450.0,
        price_precision=2,
        qty_step=Decimal("0.001"),
        min_qty=Decimal("0.001"),
        min_notional=Decimal("10.00"),
        seed_offset=202,
    ),
    "SOLUSDT": SymbolProfile(
        symbol="SOLUSDT",
        base_asset="SOL",
        quote_asset="USDT",
        base_price=Decimal("212.50"),
        volatility=0.0072,
        base_volume=19400.0,
        price_precision=2,
        qty_step=Decimal("0.01"),
        min_qty=Decimal("0.01"),
        min_notional=Decimal("10.00"),
        seed_offset=303,
    ),
}

SUPPORTED_TIMEFRAMES: tuple[str, ...] = ("15m", "1h", "4h")


@dataclass
class SimPosition:
    id: str
    symbol: str
    side: str
    quantity: Decimal
    entry_price: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    opened_at: datetime
    status: str = "OPEN"
    closed_at: datetime | None = None
    exit_price: Decimal | None = None
    realized_pnl: Decimal = Decimal("0")


@dataclass
class SimProposal:
    id: str
    symbol: str
    timeframe: str
    side: str
    order_type: str
    status: str  # PENDING_APPROVAL, APPROVED, REJECTED, SUPERSEDED, EXPIRED
    quantity: Decimal
    entry_price: Decimal
    stop_loss_price: Decimal
    take_profit_price: Decimal
    risk_amount: Decimal
    reward_risk_ratio: Decimal
    ai_verdict: str
    ai_confidence: float
    market_regime: str
    strategy_reasons: list[str]
    created_at: datetime
    decided_at: datetime | None = None
    decided_by: str | None = None
    decision_reason: str | None = None


@dataclass
class SimExecutionIntent:
    id: str
    proposal_id: str | None
    client_order_id: str
    symbol: str
    side: str
    order_type: str
    quantity: Decimal
    price: Decimal
    status: str
    execution_mode: str
    reconciliation_status: str
    intent_hash: str
    last_error: str | None
    created_at: datetime
    updated_at: datetime


@dataclass
class SimAIReview:
    id: str
    symbol: str
    timeframe: str
    candidate_action: str
    verdict: str
    outcome: str
    confidence: float
    market_regime: str
    model: str
    latency_ms: int
    reasoning: list[str]
    warnings: list[str]
    created_at: datetime


@dataclass
class SimAuditEvent:
    id: str
    action: str
    actor: str
    severity: str
    summary: str
    details: dict[str, Any]
    created_at: datetime


@dataclass
class SimSystemAlert:
    id: str
    severity: str
    code: str
    message: str
    is_resolved: bool
    created_at: datetime


@dataclass
class SimReconciliationReport:
    last_run_at: datetime
    status: str
    checked_assets: int
    balance_mismatches: int
    orphan_orders: int
    missing_local_records: int
    total_runs: int
    exchange_balances: list[dict[str, str]] = field(default_factory=list)


def _quantize_price(value: Decimal, precision: int) -> Decimal:
    step = Decimal("1").scaleb(-precision)
    return value.quantize(step, rounding=ROUND_DOWN)


def _fmt_dec(value: Decimal | None, places: int = 2) -> str | None:
    if value is None:
        return None
    step = Decimal("1").scaleb(-places)
    return f"{value.quantize(step, rounding=ROUND_DOWN)}"


def _to_float(value: Decimal | None, places: int = 2) -> float | None:
    if value is None:
        return None
    return round(float(value), places)


_LONG_DECIMAL_RE = re.compile(r"(\d+\.\d{2})\d+")


def _format_reason_numbers(reason: str) -> str:
    """Round long raw Decimal substrings (e.g. 95661.434215132...) cleanly to 2 decimal places."""
    return _LONG_DECIMAL_RE.sub(lambda m: f"{Decimal(m.group(0)).quantize(Decimal('0.01'))}", reason)


class DemoSimulationEngine:
    """In-memory deterministic simulation engine for zero-config Open-Source Demo Mode."""

    def __init__(self, settings: Settings | None = None, seed: int = 20261208) -> None:
        self.settings = settings or get_settings()
        self.base_seed = seed
        self._lock = asyncio.Lock()

        self.indicator_engine = IndicatorEngine()
        self.strategy_engine = StrategyEngine(stale_tolerance_seconds=86400)
        self.risk_engine = RiskEngine(
            max_risk_per_trade_pct=Decimal(str(self.settings.risk_per_trade_pct)),
            max_daily_loss_pct=Decimal(str(self.settings.max_daily_loss_pct)),
            max_total_drawdown_pct=Decimal(str(self.settings.max_total_drawdown_pct)),
            stop_atr_multiplier=Decimal(str(self.settings.stop_atr_multiplier)),
            target_reward_risk_ratio=Decimal(str(self.settings.target_reward_risk_ratio)),
        )
        self.reconciliation_service = ReconciliationService(local_client_order_prefix="agy-")
        self.circuit_breaker = CircuitBreaker(clock=_MonotonicClock(), failure_threshold=5, open_timeout_secs=60.0)
        self.rate_limiter = BinanceRateLimiter()

        self._reset_state()

    def _reset_state(self) -> None:
        self.rng = random.Random(self.base_seed)
        self.tick_count = 0
        self.started_at = datetime.now(UTC)

        initial_equity = Decimal(str(self.settings.demo_initial_equity)).quantize(Decimal("0.01"))
        self.starting_equity: Decimal = initial_equity
        self.realized_pnl: Decimal = Decimal("186.40")
        self.peak_equity: Decimal = initial_equity + Decimal("342.15")

        self.bot_paused: bool = False
        self.pause_reason: str | None = None
        self.paused_by: str | None = None
        self.paused_at: datetime | None = None

        self.kill_switch_active: bool = False
        self.kill_switch_reason: str | None = None
        self.kill_switch_actor: str | None = None
        self.kill_switch_updated_at: datetime | None = None

        self.candles: dict[tuple[str, str], list[Candle]] = {}
        self.latest_signals: dict[tuple[str, str], dict[str, Any]] = {}
        self.positions: list[SimPosition] = []
        self.proposals: list[SimProposal] = []
        self.intents: list[SimExecutionIntent] = []
        self.reviews: list[SimAIReview] = []
        self.audit_events: list[SimAuditEvent] = []
        self.alerts: list[SimSystemAlert] = []
        self.reconciliation_runs = 0

        self._seed_candles()
        self._seed_initial_activity()
        self.reconciliation_report = self._compute_reconciliation(record_audit=False)

    def _seed_candles(self) -> None:
        now = datetime.now(UTC)
        history_len = 84

        for symbol, profile in SYMBOL_PROFILES.items():
            for tf_idx, tf in enumerate(SUPPORTED_TIMEFRAMES):
                delta = parse_timeframe_to_timedelta(tf)
                tf_rng = random.Random(self.base_seed + profile.seed_offset + tf_idx * 37)
                latest_open = get_interval_start(now, tf) - delta
                first_open = latest_open - delta * (history_len - 1)

                price = float(profile.base_price) * (0.965 + 0.015 * (tf_idx % 2))
                tf_scale = math.sqrt(delta.total_seconds() / 900.0)
                candles_list: list[Candle] = []

                for idx in range(history_len):
                    open_time = first_open + delta * idx
                    close_time = open_time + delta - timedelta(milliseconds=1)

                    # Structured multi-phase regime (consolidation -> constructive uptrend)
                    wave = math.sin(idx * 0.17 + profile.seed_offset * 0.1) * 0.0018
                    drift = 0.00055 if idx > 36 else 0.00012
                    if symbol == "ETHUSDT" and idx >= history_len - 8:
                        drift = 0.0011
                    elif symbol == "SOLUSDT" and idx >= history_len - 10:
                        drift = 0.00085

                    shock = tf_rng.gauss(drift + wave, profile.volatility * min(tf_scale, 2.2))
                    open_p = price
                    close_p = max(open_p * (1.0 + shock), float(profile.base_price) * 0.5)

                    wick_up = abs(tf_rng.gauss(0.0, profile.volatility * 0.65 * min(tf_scale, 2.0)))
                    wick_dn = abs(tf_rng.gauss(0.0, profile.volatility * 0.65 * min(tf_scale, 2.0)))
                    high_p = max(open_p, close_p) * (1.0 + wick_up)
                    low_p = min(open_p, close_p) * max(0.95, 1.0 - wick_dn)

                    vol_mult = 0.72 + tf_rng.random() * 0.78
                    if idx >= history_len - 4:
                        vol_mult *= 1.28
                    vol = profile.base_volume * tf_scale * vol_mult

                    candle = Candle(
                        exchange="binance_testnet",
                        symbol=symbol,
                        timeframe=tf,
                        open_time=open_time,
                        close_time=close_time,
                        open=_quantize_price(Decimal(str(open_p)), profile.price_precision),
                        high=_quantize_price(Decimal(str(high_p)), profile.price_precision),
                        low=_quantize_price(Decimal(str(low_p)), profile.price_precision),
                        close=_quantize_price(Decimal(str(close_p)), profile.price_precision),
                        volume=Decimal(str(round(vol, 4))),
                        quote_volume=Decimal(str(round(vol * close_p, 2))),
                        trade_count=int(180 + vol_mult * 420),
                        is_closed=True,
                        source="paper_sim",
                        received_at=close_time,
                        created_at=close_time,
                        updated_at=close_time,
                    )
                    candles_list.append(candle)
                    price = close_p

                self.candles[(symbol, tf)] = candles_list
                self._refresh_signal_cache(symbol, tf)

    def _refresh_signal_cache(self, symbol: str, timeframe: str) -> dict[str, Any]:
        candles_list = self.candles[(symbol, timeframe)]
        snapshot = self.indicator_engine.calculate(candles_list, timeframe)
        if snapshot is None:
            return {}

        last_candle = candles_list[-1]
        last_close_dt = cast(datetime, last_candle.close_time)
        last_updated_dt = cast(datetime | None, last_candle.updated_at) or datetime.now(UTC)
        ms = MarketSnapshot(
            id=uuid.uuid4(),
            exchange="binance_testnet",
            symbol=symbol,
            timeframe=timeframe,
            candle_close_time=last_close_dt,
            indicator_version=snapshot.indicator_version,
            input_hash=hashlib.sha256(f"{symbol}:{timeframe}:{last_close_dt}:{last_candle.close}".encode()).hexdigest(),
            source_candle_updated_at=last_updated_dt,
            calculation_revision=1,
            close=snapshot.close,
            volume=snapshot.volume,
            ema20=snapshot.ema20,
            ema50=snapshot.ema50,
            rsi14=snapshot.rsi14,
            atr14=snapshot.atr14,
            volume_sma20=snapshot.volume_sma20,
            warmup_complete=snapshot.warmup_complete,
            data_quality_flags=snapshot.data_quality_flags,
        )

        has_open = any(p.symbol == symbol and p.status == "OPEN" for p in self.positions)
        candidate = self.strategy_engine.evaluate(
            snapshot=ms,
            position=PositionContext(is_open=has_open),
            evaluation_time=last_close_dt + timedelta(seconds=2),
        )

        result = {
            "symbol": symbol,
            "timeframe": timeframe,
            "action": candidate.action.value,
            "confidence": candidate.confidence,
            "reasons": [_format_reason_numbers(r) for r in candidate.reasons],
            "close": float(snapshot.close),
            "ema20": _to_float(snapshot.ema20, 2),
            "ema50": _to_float(snapshot.ema50, 2),
            "rsi14": _to_float(snapshot.rsi14, 2),
            "atr14": _to_float(snapshot.atr14, 2),
            "volume": _to_float(snapshot.volume, 2),
            "volume_sma20": _to_float(snapshot.volume_sma20, 2),
            "warmup_complete": snapshot.warmup_complete,
            "data_quality_flags": list(snapshot.data_quality_flags),
            "candle_close_time": snapshot.candle_close_time.isoformat(),
        }
        self.latest_signals[(symbol, timeframe)] = result
        return result

    def _seed_initial_activity(self) -> None:
        now = datetime.now(UTC)

        # 1. Seed one realistic open spot position on BTCUSDT using RiskEngine sizing
        btc_candles = self.candles[("BTCUSDT", "15m")]
        btc_last = Decimal(str(btc_candles[-1].close))
        btc_snap = self.indicator_engine.calculate(btc_candles, "15m")
        btc_atr = btc_snap.atr14 if btc_snap and btc_snap.atr14 else Decimal("410.00")
        btc_entry = _quantize_price(btc_last * Decimal("0.9945"), 2)
        btc_sl = _quantize_price(btc_entry - btc_atr * Decimal(str(self.settings.stop_atr_multiplier)), 2)
        btc_tp = _quantize_price(
            btc_entry + (btc_entry - btc_sl) * Decimal(str(self.settings.target_reward_risk_ratio)), 2
        )
        btc_risk_usd = self.starting_equity * Decimal(str(self.settings.risk_per_trade_pct)) / Decimal("100")
        btc_qty = max(
            SYMBOL_PROFILES["BTCUSDT"].min_qty,
            ((btc_risk_usd / max(btc_entry - btc_sl, Decimal("1"))) // Decimal("0.0001")) * Decimal("0.0001"),
        )
        # Cap at 10% portfolio exposure
        max_btc_qty = (
            ((self.starting_equity * Decimal("0.10")) / btc_entry) // Decimal("0.0001")
        ) * Decimal("0.0001")
        btc_qty = min(btc_qty, max_btc_qty)

        btc_pos = SimPosition(
            id="pos-btc-001",
            symbol="BTCUSDT",
            side="LONG",
            quantity=btc_qty,
            entry_price=btc_entry,
            stop_loss=btc_sl,
            take_profit=btc_tp,
            opened_at=now - timedelta(minutes=75),
            status="OPEN",
        )
        self.positions.append(btc_pos)

        # Refresh BTC signal now that BTC position is open
        self._refresh_signal_cache("BTCUSDT", "15m")

        # 2. Seed a pending operator-approval proposal on ETHUSDT computed via real RiskEngine
        eth_proposal = self._build_proposal_for_symbol(
            symbol="ETHUSDT",
            timeframe="15m",
            proposal_id="prop-eth-002",
            ai_verdict=AIReviewVerdict.CONFIRM.value,
            ai_confidence=0.87,
            market_regime="constructive_uptrend",
            reasons=[
                "EMA20 > EMA50 structural trend alignment",
                "Close trading above EMA20 with steady momentum",
                "RSI(14) within constructive [50, 68] range",
                "Volume expansion confirmed above 20-bar SMA",
            ],
            created_at=now - timedelta(minutes=6),
        )
        self.proposals.append(eth_proposal)

        # Historical approved proposal for BTCUSDT
        btc_prop = SimProposal(
            id="prop-btc-001",
            symbol="BTCUSDT",
            timeframe="15m",
            side="BUY",
            order_type="LIMIT",
            status="APPROVED",
            quantity=btc_qty,
            entry_price=btc_entry,
            stop_loss_price=btc_sl,
            take_profit_price=btc_tp,
            risk_amount=((btc_entry - btc_sl) * btc_qty).quantize(Decimal("0.01")),
            reward_risk_ratio=Decimal("2.00"),
            ai_verdict=AIReviewVerdict.CONFIRM.value,
            ai_confidence=0.89,
            market_regime="trending_up",
            strategy_reasons=[
                "All deterministic EMA/RSI/Volume entry gates satisfied",
                "ATR-calibrated stop loss within 0.25% equity risk budget",
            ],
            created_at=now - timedelta(minutes=78),
            decided_at=now - timedelta(minutes=76),
            decided_by="ops-lead",
            decision_reason="Risk checks verified; approved for paper validation",
        )
        self.proposals.append(btc_prop)

        # Historical rejected proposal on SOLUSDT (showing human-in-the-loop discipline)
        sol_last = Decimal(str(self.candles[("SOLUSDT", "15m")][-1].close))
        sol_prop = SimProposal(
            id="prop-sol-000",
            symbol="SOLUSDT",
            timeframe="15m",
            side="BUY",
            order_type="LIMIT",
            status="REJECTED",
            quantity=Decimal("8.50"),
            entry_price=_quantize_price(sol_last * Decimal("0.992"), 2),
            stop_loss_price=_quantize_price(sol_last * Decimal("0.974"), 2),
            take_profit_price=_quantize_price(sol_last * Decimal("1.028"), 2),
            risk_amount=Decimal("32.40"),
            reward_risk_ratio=Decimal("2.00"),
            ai_verdict=AIReviewVerdict.VETO.value,
            ai_confidence=0.79,
            market_regime="volatile_range",
            strategy_reasons=["Volume expansion near intraday resistance band"],
            created_at=now - timedelta(hours=2, minutes=15),
            decided_at=now - timedelta(hours=2, minutes=12),
            decided_by="ops-lead",
            decision_reason="AI Reviewer flagged overhead resistance & elevated spread",
        )
        self.proposals.append(sol_prop)

        # 3. Seed Execution Intents covering Phase 5A state machine statuses
        self.intents.extend(
            [
                SimExecutionIntent(
                    id="int-003",
                    proposal_id="prop-btc-001",
                    client_order_id="agy-demo-btcusdt-001",
                    symbol="BTCUSDT",
                    side="BUY",
                    order_type="LIMIT",
                    quantity=btc_qty,
                    price=btc_entry,
                    status="TEST_ORDER_VALIDATED",
                    execution_mode="PAPER_SIMULATION",
                    reconciliation_status="MATCHED",
                    intent_hash=hashlib.sha256(b"prop-btc-001:agy-demo-btcusdt-001").hexdigest()[:20],
                    last_error=None,
                    created_at=now - timedelta(minutes=76),
                    updated_at=now - timedelta(minutes=75),
                ),
                SimExecutionIntent(
                    id="int-002",
                    proposal_id=None,
                    client_order_id="agy-demo-ethusdt-000",
                    symbol="ETHUSDT",
                    side="BUY",
                    order_type="LIMIT",
                    quantity=Decimal("0.420"),
                    price=_quantize_price(Decimal(str(self.candles[("ETHUSDT", "15m")][-12].close)), 2),
                    status="TEST_ORDER_VALIDATED",
                    execution_mode="PAPER_SIMULATION",
                    reconciliation_status="MATCHED",
                    intent_hash=hashlib.sha256(b"int-002:agy-demo-ethusdt-000").hexdigest()[:20],
                    last_error=None,
                    created_at=now - timedelta(hours=3, minutes=20),
                    updated_at=now - timedelta(hours=3, minutes=19),
                ),
                SimExecutionIntent(
                    id="int-001",
                    proposal_id="prop-sol-000",
                    client_order_id="agy-demo-solusdt-000",
                    symbol="SOLUSDT",
                    side="BUY",
                    order_type="LIMIT",
                    quantity=Decimal("8.50"),
                    price=sol_prop.entry_price,
                    status="PRECHECK_FAILED",
                    execution_mode="PAPER_SIMULATION",
                    reconciliation_status="NOT_SENT",
                    intent_hash=hashlib.sha256(b"int-001:agy-demo-solusdt-000").hexdigest()[:20],
                    last_error="INVALID_APPROVAL_STATE",
                    created_at=now - timedelta(hours=2, minutes=11),
                    updated_at=now - timedelta(hours=2, minutes=11),
                ),
            ]
        )

        # 4. Seed AI Reviewer decision history
        self.reviews.extend(
            [
                SimAIReview(
                    id="rev-004",
                    symbol="ETHUSDT",
                    timeframe="15m",
                    candidate_action="ENTER_LONG",
                    verdict=AIReviewVerdict.CONFIRM.value,
                    outcome=ReviewOutcome.PASSED.value,
                    confidence=0.87,
                    market_regime="constructive_uptrend",
                    model="o3-mini (paper-sim)",
                    latency_ms=412,
                    reasoning=[
                        "EMA20 has cleanly crossed and held above EMA50 across recent 15m bars.",
                        "RSI(14) remains constructive without approaching overbought exhaustion.",
                        "ATR volatility is contained, keeping 1.5x ATR stop tightly scoped.",
                    ],
                    warnings=[],
                    created_at=now - timedelta(minutes=6),
                ),
                SimAIReview(
                    id="rev-003",
                    symbol="BTCUSDT",
                    timeframe="15m",
                    candidate_action="ENTER_LONG",
                    verdict=AIReviewVerdict.CONFIRM.value,
                    outcome=ReviewOutcome.PASSED.value,
                    confidence=0.89,
                    market_regime="trending_up",
                    model="o3-mini (paper-sim)",
                    latency_ms=385,
                    reasoning=[
                        "Spot trend structure shows higher lows above EMA20.",
                        "Volume confirmation exceeds 20-period baseline without spike exhaustion.",
                    ],
                    warnings=[],
                    created_at=now - timedelta(minutes=78),
                ),
                SimAIReview(
                    id="rev-002",
                    symbol="SOLUSDT",
                    timeframe="15m",
                    candidate_action="ENTER_LONG",
                    verdict=AIReviewVerdict.VETO.value,
                    outcome=ReviewOutcome.BLOCKED.value,
                    confidence=0.79,
                    market_regime="volatile_range",
                    model="o3-mini (paper-sim)",
                    latency_ms=468,
                    reasoning=[
                        "Intraday range shows upper wick rejections near local supply.",
                        "Short-term volatility widened relative to 20-bar baseline.",
                    ],
                    warnings=["Elevated intraday wick volatility", "Tight resistance overhead"],
                    created_at=now - timedelta(hours=2, minutes=15),
                ),
                SimAIReview(
                    id="rev-001",
                    symbol="ETHUSDT",
                    timeframe="1h",
                    candidate_action="ENTER_LONG",
                    verdict=AIReviewVerdict.CONFIRM.value,
                    outcome=ReviewOutcome.FAILED_CLOSED.value,
                    confidence=0.61,
                    market_regime="choppy_transition",
                    model="o3-mini (paper-sim)",
                    latency_ms=520,
                    reasoning=[
                        "Mild bullish tilt but conviction falls below strict 0.65 fail-closed gate.",
                    ],
                    warnings=["Confidence below ai_minimum_confidence (0.65); fail-closed to HOLD"],
                    created_at=now - timedelta(hours=4, minutes=40),
                ),
            ]
        )

        # 5. Seed Alerts & Audit Events
        self.alerts.extend(
            [
                SimSystemAlert(
                    id="alt-002",
                    severity="INFO",
                    code="PAPER_SIMULATION_ACTIVE",
                    message="Zero-config Paper Simulation Mode active. Live Binance order routing is hard-locked OFF.",
                    is_resolved=False,
                    created_at=now - timedelta(minutes=1),
                ),
                SimSystemAlert(
                    id="alt-001",
                    severity="INFO",
                    code="RECONCILIATION_CLEAN",
                    message="Local ledger matches simulated exchange balances and open orders (0 mismatches).",
                    is_resolved=True,
                    created_at=now - timedelta(minutes=14),
                ),
            ]
        )

        self.audit_events.extend(
            [
                SimAuditEvent(
                    id="aud-004",
                    action="PROPOSAL_CREATED",
                    actor="RISK_ENGINE",
                    severity="INFO",
                    summary="ETHUSDT BUY proposal queued for operator approval (R:R 2.00)",
                    details={"proposal_id": eth_proposal.id, "symbol": "ETHUSDT", "qty": str(eth_proposal.quantity)},
                    created_at=now - timedelta(minutes=6),
                ),
                SimAuditEvent(
                    id="aud-003",
                    action="INTENT_TEST_ORDER_VALIDATED",
                    actor="STATE_MACHINE",
                    severity="INFO",
                    summary="BTCUSDT intent agy-demo-btcusdt-001 passed preflight & paper validation",
                    details={"client_order_id": "agy-demo-btcusdt-001", "symbol": "BTCUSDT"},
                    created_at=now - timedelta(minutes=75),
                ),
                SimAuditEvent(
                    id="aud-002",
                    action="PROPOSAL_APPROVED",
                    actor="ops-lead",
                    severity="INFO",
                    summary="Operator approved BTCUSDT proposal after fresh risk re-validation",
                    details={"proposal_id": "prop-btc-001"},
                    created_at=now - timedelta(minutes=76),
                ),
                SimAuditEvent(
                    id="aud-001",
                    action="SIMULATION_BOOT",
                    actor="SYSTEM",
                    severity="INFO",
                    summary="Initialized deterministic paper engine (BTCUSDT, ETHUSDT, SOLUSDT across 15m/1h/4h)",
                    details={"live_trading_enabled": False, "execution_mode": self.settings.execution_mode},
                    created_at=now - timedelta(hours=4, minutes=45),
                ),
            ]
        )

    def _build_proposal_for_symbol(
        self,
        symbol: str,
        timeframe: str,
        proposal_id: str,
        ai_verdict: str,
        ai_confidence: float,
        market_regime: str,
        reasons: list[str],
        created_at: datetime,
    ) -> SimProposal:
        profile = SYMBOL_PROFILES[symbol]
        candles_list = self.candles[(symbol, timeframe)]
        snap = self.indicator_engine.calculate(candles_list, timeframe)
        close_price = snap.close if snap else Decimal(str(candles_list[-1].close))
        atr = snap.atr14 if snap and snap.atr14 else close_price * Decimal("0.008")

        equity = self._current_equity()
        context = ReviewedSignalContext(
            candidate=self._make_candidate_dto(symbol, CandidateAction.ENTER_LONG, reasons),
            ai_output=AIReviewerOutput(
                verdict=AIReviewVerdict(ai_verdict),
                confidence=ai_confidence,
                reasoning=reasons,
                market_regime=market_regime,
                warnings=[],
            ),
            portfolio=PortfolioSnapshot(
                account_reference="paper-sim-main",
                starting_equity=self.starting_equity,
                current_equity=equity,
                peak_equity=self.peak_equity,
                realized_pnl=self.realized_pnl,
                unrealized_pnl=self._total_unrealized_pnl(),
            ),
            exchange_rules=ExchangeRuleSnapshot(
                exchange="binance_testnet",
                symbol=symbol,
                tradable_status="TRADING",
                limit_quantity_step=profile.qty_step,
                minimum_quantity=profile.min_qty,
                maximum_quantity=Decimal("100000"),
                minimum_notional=profile.min_notional,
            ),
            daily_state=DailyRiskState(
                account_reference="paper-sim-main",
                exchange="binance_testnet",
                trading_day_utc=created_at.strftime("%Y-%m-%d"),
            ),
            bot_state=BotState(paused=False),
            market_context=MarketExecutionContext(
                payload={"close": str(close_price), "atr14": str(atr)},
                context_hash=hashlib.sha256(f"{symbol}:{close_price}:{atr}".encode()).hexdigest(),
            ),
        )
        eval_res = self.risk_engine.evaluate(context)
        qty = eval_res.adjusted_quantity or profile.min_qty
        # Also apply max_position_value_pct cap (10% of equity)
        max_cap_qty = (
            ((equity * Decimal(str(self.settings.max_position_value_pct)) / Decimal("100")) / close_price)
            // profile.qty_step
        ) * profile.qty_step
        if max_cap_qty >= profile.min_qty:
            qty = min(qty, max_cap_qty)

        stop_loss = _quantize_price(
            eval_res.stop_loss_price or (close_price - atr * Decimal(str(self.settings.stop_atr_multiplier))),
            profile.price_precision,
        )
        take_profit = _quantize_price(
            eval_res.take_profit_price
            or (close_price + (close_price - stop_loss) * Decimal(str(self.settings.target_reward_risk_ratio))),
            profile.price_precision,
        )
        risk_amount = ((close_price - stop_loss) * qty).quantize(Decimal("0.01"))

        return SimProposal(
            id=proposal_id,
            symbol=symbol,
            timeframe=timeframe,
            side="BUY",
            order_type="LIMIT",
            status="PENDING_APPROVAL",
            quantity=qty,
            entry_price=_quantize_price(close_price, profile.price_precision),
            stop_loss_price=stop_loss,
            take_profit_price=take_profit,
            risk_amount=risk_amount,
            reward_risk_ratio=Decimal(str(self.settings.target_reward_risk_ratio)).quantize(Decimal("0.01")),
            ai_verdict=ai_verdict,
            ai_confidence=ai_confidence,
            market_regime=market_regime,
            strategy_reasons=reasons,
            created_at=created_at,
        )

    @staticmethod
    def _make_candidate_dto(symbol: str, action: CandidateAction, reasons: list[str]) -> Any:
        from app.strategy.schemas import StrategyCandidateDTO

        return StrategyCandidateDTO(
            id=uuid.uuid4(),
            market_snapshot_id=uuid.uuid4(),
            strategy_version=StrategyEngine.VERSION,
            strategy_config_hash=hashlib.sha256(symbol.encode()).hexdigest(),
            input_hash=hashlib.sha256(f"{symbol}:{action.value}".encode()).hexdigest(),
            supersedes_candidate_id=None,
            action=action,
            confidence=1.0 if action != CandidateAction.HOLD else 0.0,
            reasons=reasons,
            created_at=datetime.now(UTC),
        )

    def _latest_price(self, symbol: str) -> Decimal:
        return Decimal(str(self.candles[(symbol, "15m")][-1].close))

    def _position_unrealized_pnl(self, pos: SimPosition) -> Decimal:
        if pos.status != "OPEN":
            return Decimal("0")
        mark = self._latest_price(pos.symbol)
        return ((mark - pos.entry_price) * pos.quantity).quantize(Decimal("0.01"))

    def _total_unrealized_pnl(self) -> Decimal:
        return sum((self._position_unrealized_pnl(p) for p in self.positions if p.status == "OPEN"), Decimal("0"))

    def _current_equity(self) -> Decimal:
        return (self.starting_equity + self.realized_pnl + self._total_unrealized_pnl()).quantize(Decimal("0.01"))

    def _daily_pnl(self) -> Decimal:
        return (self.realized_pnl + self._total_unrealized_pnl()).quantize(Decimal("0.01"))

    def _daily_loss_pct(self) -> Decimal:
        equity = self._current_equity()
        return max(
            Decimal("0"),
            ((self.starting_equity - equity) / self.starting_equity * Decimal("100")).quantize(Decimal("0.01")),
        )

    def _total_drawdown_pct(self) -> Decimal:
        equity = self._current_equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        return max(
            Decimal("0"),
            ((self.peak_equity - equity) / self.peak_equity * Decimal("100")).quantize(Decimal("0.01")),
        )

    def _open_exposure_usd(self) -> Decimal:
        return sum(
            (self._latest_price(p.symbol) * p.quantity for p in self.positions if p.status == "OPEN"),
            Decimal("0"),
        ).quantize(Decimal("0.01"))

    def _append_audit(
        self,
        action: str,
        actor: str,
        summary: str,
        severity: str = "INFO",
        details: dict[str, Any] | None = None,
    ) -> None:
        event = SimAuditEvent(
            id=f"aud-{uuid.uuid4().hex[:8]}",
            action=action,
            actor=actor,
            severity=severity,
            summary=summary,
            details=details or {},
            created_at=datetime.now(UTC),
        )
        self.audit_events.insert(0, event)
        del self.audit_events[60:]

    def _compute_reconciliation(self, record_audit: bool = False, actor: str = "SYSTEM") -> SimReconciliationReport:
        # Build matching simulated exchange balances & local ledger balances
        open_positions = [p for p in self.positions if p.status == "OPEN"]
        exposure = self._open_exposure_usd()
        usdt_free = max(Decimal("0"), self._current_equity() - exposure).quantize(Decimal("0.01"))

        local_balances: dict[str, Decimal] = {"USDT": usdt_free}
        exchange_balances: list[dict[str, str]] = [
            {"asset": "USDT", "free": str(usdt_free), "locked": "0.00"}
        ]
        for pos in open_positions:
            base = SYMBOL_PROFILES[pos.symbol].base_asset
            local_balances[base] = local_balances.get(base, Decimal("0")) + pos.quantity
            exchange_balances.append({"asset": base, "free": str(pos.quantity), "locked": "0"})

        mismatches = self.reconciliation_service.reconcile_balances(exchange_balances, local_balances)
        orphans = self.reconciliation_service.detect_orphan_exchange_order([], self.intents)
        missing = self.reconciliation_service.detect_missing_local_record([], self.intents)

        self.reconciliation_runs += 1
        status = "CLEAN" if not mismatches and not orphans and not missing else "DRIFT_DETECTED"
        report = SimReconciliationReport(
            last_run_at=datetime.now(UTC),
            status=status,
            checked_assets=len(local_balances),
            balance_mismatches=len(mismatches),
            orphan_orders=len(orphans),
            missing_local_records=len(missing),
            total_runs=self.reconciliation_runs,
            exchange_balances=exchange_balances,
        )
        if record_audit:
            self._append_audit(
                action="RECONCILIATION_COMPLETED",
                actor=actor,
                summary=f"Read-only reconciliation finished: {status} ({len(local_balances)} assets, 0 orphans)",
                details={
                    "status": status,
                    "balance_mismatches": len(mismatches),
                    "orphan_orders": len(orphans),
                },
            )
        return report

    def _compute_series_indicators(self, candles_list: list[Candle]) -> dict[str, list[float | None]]:
        ema20_calc = EMA(20)
        ema50_calc = EMA(50)
        rsi14_calc = RSI(14)
        atr14_calc = ATR(14)

        closes: list[Decimal] = [Decimal(str(c.close)) for c in candles_list]
        highs: list[Decimal] = [Decimal(str(c.high)) for c in candles_list]
        lows: list[Decimal] = [Decimal(str(c.low)) for c in candles_list]
        volumes: list[Decimal] = [Decimal(str(c.volume)) for c in candles_list]

        ema20_series: list[float | None] = []
        ema50_series: list[float | None] = []
        rsi14_series: list[float | None] = []
        atr14_series: list[float | None] = []
        vol_sma_series: list[float | None] = []

        for idx in range(len(candles_list)):
            c_slice = closes[: idx + 1]
            h_slice = highs[: idx + 1]
            l_slice = lows[: idx + 1]
            v_slice = volumes[: idx + 1]

            ema20_series.append(_to_float(ema20_calc.calculate(c_slice), 2))
            ema50_series.append(_to_float(ema50_calc.calculate(c_slice), 2))
            rsi14_series.append(_to_float(rsi14_calc.calculate(c_slice), 2))
            atr14_series.append(_to_float(atr14_calc.calculate(h_slice, l_slice, c_slice), 2))
            if len(v_slice) >= 20:
                vol_sma_series.append(_to_float(sum(v_slice[-20:], Decimal("0")) / Decimal("20"), 2))
            else:
                vol_sma_series.append(None)

        return {
            "ema20": ema20_series,
            "ema50": ema50_series,
            "rsi14": rsi14_series,
            "atr14": atr14_series,
            "volume_sma20": vol_sma_series,
        }

    # --- Read Endpoints Data ---

    def get_overview(self) -> dict[str, Any]:
        equity = self._current_equity()
        daily_pnl = self._daily_pnl()
        daily_pnl_pct = ((daily_pnl / self.starting_equity) * Decimal("100")).quantize(Decimal("0.01"))
        drawdown_pct = self._total_drawdown_pct()
        exposure = self._open_exposure_usd()
        exposure_pct = ((exposure / equity) * Decimal("100")).quantize(Decimal("0.01")) if equity > 0 else Decimal("0")

        open_positions = [p for p in self.positions if p.status == "OPEN"]
        pending_proposals = [p for p in self.proposals if p.status == "PENDING_APPROVAL"]
        validated_intents = [i for i in self.intents if i.status == "TEST_ORDER_VALIDATED"]
        passed_reviews = [r for r in self.reviews if r.outcome == ReviewOutcome.PASSED.value]

        tickers: list[dict[str, Any]] = []
        for symbol in SYMBOL_PROFILES:
            c_list = self.candles[(symbol, "15m")]
            last_close = float(c_list[-1].close)
            prev_close = float(c_list[-25].close) if len(c_list) >= 25 else float(c_list[0].close)
            change_pct = round(((last_close - prev_close) / prev_close) * 100.0, 2) if prev_close else 0.0
            sig = self.latest_signals.get((symbol, "15m"), {})
            tickers.append(
                {
                    "symbol": symbol,
                    "price": last_close,
                    "change_24h_pct": change_pct,
                    "rsi14": sig.get("rsi14"),
                    "atr14": sig.get("atr14"),
                    "action": sig.get("action", "HOLD"),
                    "has_position": any(p.symbol == symbol for p in open_positions),
                }
            )

        return {
            "app_version": self.settings.app_version,
            "mode": "DEMO_PAPER_SIMULATION" if self.settings.app_demo_mode else self.settings.execution_mode,
            "demo_mode": self.settings.app_demo_mode,
            "execution_mode": self.settings.execution_mode,
            "live_trading_enabled": self.settings.live_trading_enabled,
            "human_approval_required": self.settings.human_approval_required,
            "tick_count": self.tick_count,
            "server_time": datetime.now(UTC).isoformat(),
            "bot_status": {
                "paused": self.bot_paused,
                "pause_reason": self.pause_reason,
                "kill_switch_active": self.kill_switch_active,
                "kill_switch_reason": self.kill_switch_reason,
                "circuit_breaker_state": self.circuit_breaker.state.value,
                "rate_limiter_cooldown": self.rate_limiter.in_cooldown(),
                "rate_limiter_banned": self.rate_limiter.is_banned(),
                "operational_state": (
                    "HALTED_KILL_SWITCH"
                    if self.kill_switch_active
                    else ("PAUSED" if self.bot_paused else "RUNNING_PAPER")
                ),
            },
            "kpis": {
                "equity": float(equity),
                "starting_equity": float(self.starting_equity),
                "peak_equity": float(self.peak_equity),
                "daily_pnl": float(daily_pnl),
                "daily_pnl_pct": float(daily_pnl_pct),
                "realized_pnl": float(self.realized_pnl),
                "unrealized_pnl": float(self._total_unrealized_pnl()),
                "daily_loss_pct": float(self._daily_loss_pct()),
                "max_daily_loss_pct": self.settings.max_daily_loss_pct,
                "total_drawdown_pct": float(drawdown_pct),
                "max_total_drawdown_pct": self.settings.max_total_drawdown_pct,
                "open_exposure_usd": float(exposure),
                "open_exposure_pct": float(exposure_pct),
                "open_positions_count": len(open_positions),
                "max_open_positions": self.settings.max_open_positions,
                "pending_proposals_count": len(pending_proposals),
                "validated_intents_count": len(validated_intents),
                "total_intents_count": len(self.intents),
                "ai_pass_rate_pct": round((len(passed_reviews) / len(self.reviews)) * 100.0, 1)
                if self.reviews
                else 0.0,
            },
            "symbols": list(SYMBOL_PROFILES.keys()),
            "timeframes": list(SUPPORTED_TIMEFRAMES),
            "tickers": tickers,
            "reconciliation": {
                "status": self.reconciliation_report.status,
                "last_run_at": self.reconciliation_report.last_run_at.isoformat(),
                "checked_assets": self.reconciliation_report.checked_assets,
                "balance_mismatches": self.reconciliation_report.balance_mismatches,
                "orphan_orders": self.reconciliation_report.orphan_orders,
                "total_runs": self.reconciliation_report.total_runs,
            },
        }

    def get_candles(self, symbol: str = "BTCUSDT", timeframe: str = "15m", limit: int = 80) -> dict[str, Any]:
        norm_symbol = symbol.upper()
        if norm_symbol not in SYMBOL_PROFILES:
            raise ValueError(f"Unsupported symbol: {symbol}")
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        clamped_limit = max(20, min(limit, 120))
        all_candles = self.candles[(norm_symbol, timeframe)]
        series = self._compute_series_indicators(all_candles)

        start_idx = max(0, len(all_candles) - clamped_limit)
        candles_payload: list[dict[str, Any]] = []
        for idx in range(start_idx, len(all_candles)):
            c = all_candles[idx]
            candles_payload.append(
                {
                    "open_time": c.open_time.isoformat(),
                    "close_time": c.close_time.isoformat(),
                    "open": float(c.open),
                    "high": float(c.high),
                    "low": float(c.low),
                    "close": float(c.close),
                    "volume": float(c.volume),
                    "ema20": series["ema20"][idx],
                    "ema50": series["ema50"][idx],
                    "rsi14": series["rsi14"][idx],
                    "atr14": series["atr14"][idx],
                    "volume_sma20": series["volume_sma20"][idx],
                }
            )

        active_pos = next((p for p in self.positions if p.symbol == norm_symbol and p.status == "OPEN"), None)
        position_overlay = None
        if active_pos:
            position_overlay = {
                "entry_price": float(active_pos.entry_price),
                "stop_loss": float(active_pos.stop_loss),
                "take_profit": float(active_pos.take_profit),
                "quantity": float(active_pos.quantity),
                "unrealized_pnl": float(self._position_unrealized_pnl(active_pos)),
            }

        return {
            "symbol": norm_symbol,
            "timeframe": timeframe,
            "price_precision": SYMBOL_PROFILES[norm_symbol].price_precision,
            "candles": candles_payload,
            "latest_signal": self.latest_signals.get((norm_symbol, timeframe), {}),
            "position_overlay": position_overlay,
        }

    def get_orders(self) -> dict[str, Any]:
        positions_payload: list[dict[str, Any]] = []
        for p in self.positions:
            mark_price = self._latest_price(p.symbol)
            unrealized = self._position_unrealized_pnl(p) if p.status == "OPEN" else Decimal("0")
            notional = (mark_price * p.quantity).quantize(Decimal("0.01"))
            pnl_pct = (
                ((mark_price - p.entry_price) / p.entry_price * Decimal("100")).quantize(Decimal("0.01"))
                if p.entry_price > 0
                else Decimal("0")
            )
            positions_payload.append(
                {
                    "id": p.id,
                    "symbol": p.symbol,
                    "side": p.side,
                    "status": p.status,
                    "quantity": float(p.quantity),
                    "entry_price": float(p.entry_price),
                    "mark_price": float(mark_price),
                    "stop_loss": float(p.stop_loss),
                    "take_profit": float(p.take_profit),
                    "notional_usd": float(notional),
                    "unrealized_pnl": float(unrealized),
                    "realized_pnl": float(p.realized_pnl),
                    "pnl_pct": float(pnl_pct),
                    "opened_at": p.opened_at.isoformat(),
                    "closed_at": p.closed_at.isoformat() if p.closed_at else None,
                }
            )

        proposals_payload = [
            {
                "id": pr.id,
                "symbol": pr.symbol,
                "timeframe": pr.timeframe,
                "side": pr.side,
                "order_type": pr.order_type,
                "status": pr.status,
                "quantity": float(pr.quantity),
                "entry_price": float(pr.entry_price),
                "stop_loss_price": float(pr.stop_loss_price),
                "take_profit_price": float(pr.take_profit_price),
                "risk_amount": float(pr.risk_amount),
                "reward_risk_ratio": float(pr.reward_risk_ratio),
                "ai_verdict": pr.ai_verdict,
                "ai_confidence": pr.ai_confidence,
                "market_regime": pr.market_regime,
                "strategy_reasons": pr.strategy_reasons,
                "created_at": pr.created_at.isoformat(),
                "decided_at": pr.decided_at.isoformat() if pr.decided_at else None,
                "decided_by": pr.decided_by,
                "decision_reason": pr.decision_reason,
            }
            for pr in self.proposals
        ]

        intents_payload = [
            {
                "id": it.id,
                "proposal_id": it.proposal_id,
                "client_order_id": it.client_order_id,
                "symbol": it.symbol,
                "side": it.side,
                "order_type": it.order_type,
                "quantity": float(it.quantity),
                "price": float(it.price),
                "status": it.status,
                "execution_mode": it.execution_mode,
                "reconciliation_status": it.reconciliation_status,
                "intent_hash": it.intent_hash,
                "last_error": it.last_error,
                "created_at": it.created_at.isoformat(),
                "updated_at": it.updated_at.isoformat(),
            }
            for it in self.intents
        ]

        return {
            "positions": positions_payload,
            "proposals": proposals_payload,
            "execution_intents": intents_payload,
        }

    def get_reviews(self) -> dict[str, Any]:
        counts = {
            "passed": sum(1 for r in self.reviews if r.outcome == ReviewOutcome.PASSED.value),
            "blocked": sum(1 for r in self.reviews if r.outcome == ReviewOutcome.BLOCKED.value),
            "failed_closed": sum(1 for r in self.reviews if r.outcome == ReviewOutcome.FAILED_CLOSED.value),
            "total": len(self.reviews),
        }
        return {
            "policy": {
                "ai_minimum_confidence": self.settings.ai_minimum_confidence,
                "fail_closed_semantics": True,
                "can_override_risk_engine": False,
                "has_exchange_credentials": False,
            },
            "summary": counts,
            "reviews": [
                {
                    "id": r.id,
                    "symbol": r.symbol,
                    "timeframe": r.timeframe,
                    "candidate_action": r.candidate_action,
                    "verdict": r.verdict,
                    "outcome": r.outcome,
                    "confidence": r.confidence,
                    "market_regime": r.market_regime,
                    "model": r.model,
                    "latency_ms": r.latency_ms,
                    "reasoning": r.reasoning,
                    "warnings": r.warnings,
                    "created_at": r.created_at.isoformat(),
                }
                for r in self.reviews
            ],
        }

    def get_risk(self) -> dict[str, Any]:
        equity = self._current_equity()
        exposure = self._open_exposure_usd()
        exposure_pct = ((exposure / equity) * Decimal("100")).quantize(Decimal("0.01")) if equity > 0 else Decimal("0")

        return {
            "policy": {
                "risk_per_trade_pct": self.settings.risk_per_trade_pct,
                "max_daily_loss_pct": self.settings.max_daily_loss_pct,
                "max_total_drawdown_pct": self.settings.max_total_drawdown_pct,
                "max_position_value_pct": self.settings.max_position_value_pct,
                "max_open_positions": self.settings.max_open_positions,
                "stop_atr_multiplier": self.settings.stop_atr_multiplier,
                "minimum_reward_risk": self.settings.minimum_reward_risk,
                "target_reward_risk_ratio": self.settings.target_reward_risk_ratio,
                "max_signal_age_seconds": self.settings.max_signal_age_seconds,
                "max_price_deviation_pct": self.settings.max_price_deviation_pct,
                "max_spread_pct": self.settings.max_spread_pct,
                "ai_minimum_confidence": self.settings.ai_minimum_confidence,
                "allow_leverage": self.settings.allow_leverage,
                "allow_short": self.settings.allow_short,
                "human_approval_required": self.settings.human_approval_required,
                "live_trading_enabled": self.settings.live_trading_enabled,
                "execution_mode": self.settings.execution_mode,
            },
            "live_metrics": {
                "daily_loss_pct": float(self._daily_loss_pct()),
                "total_drawdown_pct": float(self._total_drawdown_pct()),
                "open_exposure_pct": float(exposure_pct),
                "open_positions_count": sum(1 for p in self.positions if p.status == "OPEN"),
            },
            "controls": {
                "bot_paused": self.bot_paused,
                "pause_reason": self.pause_reason,
                "paused_by": self.paused_by,
                "paused_at": self.paused_at.isoformat() if self.paused_at else None,
                "kill_switch_active": self.kill_switch_active,
                "kill_switch_reason": self.kill_switch_reason,
                "kill_switch_actor": self.kill_switch_actor,
                "kill_switch_updated_at": self.kill_switch_updated_at.isoformat()
                if self.kill_switch_updated_at
                else None,
            },
            "circuit_breaker": {
                "state": self.circuit_breaker.state.value,
                "consecutive_failures": self.circuit_breaker.consecutive_failure_count,
                "failure_threshold": self.circuit_breaker.failure_threshold,
                "open_timeout_secs": self.circuit_breaker.open_timeout_secs,
                "healthy": self.circuit_breaker.state == CircuitState.CLOSED,
            },
            "rate_limiter": {
                "in_cooldown": self.rate_limiter.in_cooldown(),
                "is_banned": self.rate_limiter.is_banned(),
                "status": "BANNED"
                if self.rate_limiter.is_banned()
                else ("COOLDOWN" if self.rate_limiter.in_cooldown() else "NOMINAL"),
            },
            "reconciliation": {
                "status": self.reconciliation_report.status,
                "last_run_at": self.reconciliation_report.last_run_at.isoformat(),
                "checked_assets": self.reconciliation_report.checked_assets,
                "balance_mismatches": self.reconciliation_report.balance_mismatches,
                "orphan_orders": self.reconciliation_report.orphan_orders,
                "missing_local_records": self.reconciliation_report.missing_local_records,
                "total_runs": self.reconciliation_report.total_runs,
                "exchange_balances": self.reconciliation_report.exchange_balances,
            },
            "alerts": [
                {
                    "id": a.id,
                    "severity": a.severity,
                    "code": a.code,
                    "message": a.message,
                    "is_resolved": a.is_resolved,
                    "created_at": a.created_at.isoformat(),
                }
                for a in self.alerts[:20]
            ],
            "audit_events": [
                {
                    "id": e.id,
                    "action": e.action,
                    "actor": e.actor,
                    "severity": e.severity,
                    "summary": e.summary,
                    "details": e.details,
                    "created_at": e.created_at.isoformat(),
                }
                for e in self.audit_events[:30]
            ],
        }

    # --- Control & Interactive Mutation Methods ---

    async def pause_bot(self, reason: str, operator_id: str) -> dict[str, Any]:
        async with self._lock:
            if self.bot_paused:
                raise ValueError("Bot is already paused")
            self.bot_paused = True
            self.pause_reason = reason
            self.paused_by = operator_id
            self.paused_at = datetime.now(UTC)
            self._append_audit(
                action="BOT_PAUSED",
                actor=operator_id,
                severity="WARNING",
                summary=f"Trading pipeline paused by {operator_id}: {reason}",
                details={"reason": reason},
            )
            return self.get_overview()["bot_status"]  # type: ignore[no-any-return]

    async def resume_bot(self, reason: str, operator_id: str) -> dict[str, Any]:
        async with self._lock:
            if not self.bot_paused:
                raise ValueError("Bot is not paused")
            self.bot_paused = False
            self.pause_reason = None
            self.paused_by = None
            self.paused_at = None
            self._append_audit(
                action="BOT_RESUMED",
                actor=operator_id,
                severity="INFO",
                summary=f"Trading pipeline resumed by {operator_id}: {reason}",
                details={"reason": reason},
            )
            return self.get_overview()["bot_status"]  # type: ignore[no-any-return]

    async def activate_kill_switch(self, reason: str, operator_id: str) -> dict[str, Any]:
        async with self._lock:
            self.kill_switch_active = True
            self.kill_switch_reason = reason
            self.kill_switch_actor = operator_id
            self.kill_switch_updated_at = datetime.now(UTC)

            self.alerts.insert(
                0,
                SimSystemAlert(
                    id=f"alt-{uuid.uuid4().hex[:8]}",
                    severity="CRITICAL",
                    code="KILL_SWITCH_ACTIVE",
                    message=f"Persistent Kill Switch activated by {operator_id}: {reason}",
                    is_resolved=False,
                    created_at=datetime.now(UTC),
                ),
            )
            self._append_audit(
                action="KILL_SWITCH_ACTIVATED",
                actor=operator_id,
                severity="CRITICAL",
                summary=f"Persistent Kill Switch ENGAGED by {operator_id}: {reason}",
                details={"reason": reason},
            )
            return self.get_overview()["bot_status"]  # type: ignore[no-any-return]

    async def reset_kill_switch(self, reason: str, confirmation: str, operator_id: str) -> dict[str, Any]:
        async with self._lock:
            if confirmation.strip() != "I CONFIRM RESET":
                raise PermissionError("Confirmation phrase must be exactly 'I CONFIRM RESET'")
            if not self.kill_switch_active:
                raise ValueError("Kill Switch is not currently active")

            self.kill_switch_active = False
            self.kill_switch_reason = None
            self.kill_switch_actor = operator_id
            self.kill_switch_updated_at = datetime.now(UTC)

            for alert in self.alerts:
                if alert.code == "KILL_SWITCH_ACTIVE":
                    alert.is_resolved = True

            self._append_audit(
                action="KILL_SWITCH_RESET",
                actor=operator_id,
                severity="WARNING",
                summary=f"Kill Switch manually reset by {operator_id}: {reason}",
                details={"reason": reason},
            )
            return self.get_overview()["bot_status"]  # type: ignore[no-any-return]

    async def approve_proposal(self, proposal_id: str, operator_id: str) -> dict[str, Any]:
        async with self._lock:
            proposal = next((p for p in self.proposals if p.id == proposal_id), None)
            if proposal is None:
                raise KeyError(f"Proposal {proposal_id} not found")
            if proposal.status != "PENDING_APPROVAL":
                raise ValueError(f"Proposal is already in terminal state: {proposal.status}")
            if self.kill_switch_active:
                raise ValueError("Cannot approve proposal while Persistent Kill Switch is active")
            if self.bot_paused:
                raise ValueError("Cannot approve proposal while bot is paused")

            # Re-validate via real RiskEngine before approving
            profile = SYMBOL_PROFILES[proposal.symbol]
            mark_price = self._latest_price(proposal.symbol)
            candles_list = self.candles[(proposal.symbol, proposal.timeframe)]
            snap = self.indicator_engine.calculate(candles_list, proposal.timeframe)
            atr = snap.atr14 if snap and snap.atr14 else mark_price * Decimal("0.008")

            context = ReviewedSignalContext(
                candidate=self._make_candidate_dto(proposal.symbol, CandidateAction.ENTER_LONG, proposal.strategy_reasons),
                ai_output=AIReviewerOutput(
                    verdict=AIReviewVerdict.CONFIRM,
                    confidence=proposal.ai_confidence,
                    reasoning=proposal.strategy_reasons,
                    market_regime=proposal.market_regime,
                    warnings=[],
                ),
                portfolio=PortfolioSnapshot(
                    account_reference="paper-sim-main",
                    starting_equity=self.starting_equity,
                    current_equity=self._current_equity(),
                    peak_equity=self.peak_equity,
                    realized_pnl=self.realized_pnl,
                    unrealized_pnl=self._total_unrealized_pnl(),
                ),
                exchange_rules=ExchangeRuleSnapshot(
                    exchange="binance_testnet",
                    symbol=proposal.symbol,
                    tradable_status="TRADING",
                    limit_quantity_step=profile.qty_step,
                    minimum_quantity=profile.min_qty,
                    maximum_quantity=Decimal("100000"),
                    minimum_notional=profile.min_notional,
                ),
                daily_state=DailyRiskState(
                    account_reference="paper-sim-main",
                    exchange="binance_testnet",
                    trading_day_utc=datetime.now(UTC).strftime("%Y-%m-%d"),
                ),
                bot_state=BotState(paused=self.bot_paused),
                market_context=MarketExecutionContext(
                    payload={"close": str(mark_price), "atr14": str(atr)},
                    context_hash=hashlib.sha256(f"{proposal.symbol}:{mark_price}:{atr}".encode()).hexdigest(),
                ),
            )
            eval_res = self.risk_engine.evaluate(context)
            if not eval_res.is_approved:
                proposal.status = "REJECTED"
                proposal.decided_at = datetime.now(UTC)
                proposal.decided_by = operator_id
                proposal.decision_reason = f"Risk re-validation rejected: {eval_res.rejection_reason}"
                self._append_audit(
                    action="PROPOSAL_REVALIDATION_FAILED",
                    actor=operator_id,
                    severity="WARNING",
                    summary=f"{proposal.symbol} proposal rejected during fresh risk check: {eval_res.rejection_reason}",
                    details={"proposal_id": proposal.id, "reason": eval_res.rejection_reason},
                )
                raise ValueError(f"Fresh risk re-validation rejected proposal: {eval_res.rejection_reason}")

            now = datetime.now(UTC)
            proposal.status = "APPROVED"
            proposal.decided_at = now
            proposal.decided_by = operator_id
            proposal.decision_reason = "Approved after fresh deterministic risk re-validation"

            cid = f"agy-demo-{proposal.symbol.lower()}-{uuid.uuid4().hex[:6]}"
            intent = SimExecutionIntent(
                id=f"int-{uuid.uuid4().hex[:6]}",
                proposal_id=proposal.id,
                client_order_id=cid,
                symbol=proposal.symbol,
                side=proposal.side,
                order_type=proposal.order_type,
                quantity=proposal.quantity,
                price=mark_price,
                status="TEST_ORDER_VALIDATED",
                execution_mode="PAPER_SIMULATION",
                reconciliation_status="MATCHED",
                intent_hash=hashlib.sha256(f"{proposal.id}:{cid}".encode()).hexdigest()[:20],
                last_error=None,
                created_at=now,
                updated_at=now,
            )
            self.intents.insert(0, intent)

            # Open simulated spot position if under cap (paper portfolio tracking)
            new_pos = SimPosition(
                id=f"pos-{proposal.symbol.lower()}-{uuid.uuid4().hex[:4]}",
                symbol=proposal.symbol,
                side="LONG",
                quantity=proposal.quantity,
                entry_price=mark_price,
                stop_loss=proposal.stop_loss_price,
                take_profit=proposal.take_profit_price,
                opened_at=now,
                status="OPEN",
            )
            self.positions.insert(0, new_pos)
            self._refresh_signal_cache(proposal.symbol, proposal.timeframe)
            self.reconciliation_report = self._compute_reconciliation(record_audit=False)

            self._append_audit(
                action="PROPOSAL_APPROVED",
                actor=operator_id,
                severity="INFO",
                summary=f"Approved {proposal.symbol} BUY {proposal.quantity} @ ${mark_price}; intent {cid} validated",
                details={"proposal_id": proposal.id, "client_order_id": cid, "symbol": proposal.symbol},
            )
            return {
                "status": "approved",
                "proposal_id": proposal.id,
                "client_order_id": cid,
                "position_id": new_pos.id,
            }

    async def reject_proposal(self, proposal_id: str, reason: str, operator_id: str) -> dict[str, Any]:
        async with self._lock:
            proposal = next((p for p in self.proposals if p.id == proposal_id), None)
            if proposal is None:
                raise KeyError(f"Proposal {proposal_id} not found")
            if proposal.status != "PENDING_APPROVAL":
                raise ValueError(f"Proposal is already in terminal state: {proposal.status}")

            proposal.status = "REJECTED"
            proposal.decided_at = datetime.now(UTC)
            proposal.decided_by = operator_id
            proposal.decision_reason = reason

            self._append_audit(
                action="PROPOSAL_REJECTED",
                actor=operator_id,
                severity="INFO",
                summary=f"Operator rejected {proposal.symbol} proposal ({proposal.id}): {reason}",
                details={"proposal_id": proposal.id, "reason": reason},
            )
            return {"status": "rejected", "proposal_id": proposal.id}

    async def step_market(self, steps: int = 1, focus_symbol: str | None = None) -> dict[str, Any]:
        clamped_steps = max(1, min(steps, 10))
        events_emitted: list[str] = []

        async with self._lock:
            for _ in range(clamped_steps):
                self.tick_count += 1
                for symbol, profile in SYMBOL_PROFILES.items():
                    for tf in SUPPORTED_TIMEFRAMES:
                        c_list = self.candles[(symbol, tf)]
                        prev = c_list[-1]
                        delta = parse_timeframe_to_timedelta(tf)
                        prev_close_dt = cast(datetime, prev.close_time)
                        next_open_time = prev_close_dt + timedelta(milliseconds=1)
                        next_close_time = next_open_time + delta - timedelta(milliseconds=1)

                        tf_scale = math.sqrt(delta.total_seconds() / 900.0)
                        open_p = float(prev.close)
                        shock = self.rng.gauss(0.00045, profile.volatility * min(tf_scale, 2.0))
                        close_p = max(open_p * (1.0 + shock), float(profile.base_price) * 0.5)
                        wick_up = abs(self.rng.gauss(0.0, profile.volatility * 0.55 * min(tf_scale, 1.8)))
                        wick_dn = abs(self.rng.gauss(0.0, profile.volatility * 0.55 * min(tf_scale, 1.8)))
                        high_p = max(open_p, close_p) * (1.0 + wick_up)
                        low_p = min(open_p, close_p) * max(0.95, 1.0 - wick_dn)
                        vol = profile.base_volume * tf_scale * (0.78 + self.rng.random() * 0.95)

                        new_candle = Candle(
                            exchange="binance_testnet",
                            symbol=symbol,
                            timeframe=tf,
                            open_time=next_open_time,
                            close_time=next_close_time,
                            open=_quantize_price(Decimal(str(open_p)), profile.price_precision),
                            high=_quantize_price(Decimal(str(high_p)), profile.price_precision),
                            low=_quantize_price(Decimal(str(low_p)), profile.price_precision),
                            close=_quantize_price(Decimal(str(close_p)), profile.price_precision),
                            volume=Decimal(str(round(vol, 4))),
                            quote_volume=Decimal(str(round(vol * close_p, 2))),
                            trade_count=int(210 + self.rng.random() * 380),
                            is_closed=True,
                            source="paper_sim",
                            received_at=datetime.now(UTC),
                            created_at=datetime.now(UTC),
                            updated_at=datetime.now(UTC),
                        )
                        c_list.append(new_candle)
                        if len(c_list) > 120:
                            c_list.pop(0)

                        sig = self._refresh_signal_cache(symbol, tf)

                        # Evaluate deterministic strategy + AI reviewer on 15m close if running
                        if tf == "15m" and not self.bot_paused and not self.kill_switch_active:
                            if sig.get("action") == CandidateAction.ENTER_LONG.value:
                                has_pending = any(
                                    p.symbol == symbol and p.status == "PENDING_APPROVAL"
                                    for p in self.proposals
                                )
                                if not has_pending:
                                    verdict_roll = self.rng.random()
                                    if verdict_roll >= 0.35:
                                        conf = round(0.76 + self.rng.random() * 0.16, 2)
                                        verdict = AIReviewVerdict.CONFIRM.value
                                        outcome = ReviewOutcome.PASSED.value
                                        regime = "constructive_uptrend"
                                        warnings: list[str] = []
                                        prop = self._build_proposal_for_symbol(
                                            symbol=symbol,
                                            timeframe="15m",
                                            proposal_id=f"prop-{symbol.lower()[:3]}-{uuid.uuid4().hex[:5]}",
                                            ai_verdict=verdict,
                                            ai_confidence=conf,
                                            market_regime=regime,
                                            reasons=list(sig.get("reasons", [])),
                                            created_at=datetime.now(UTC),
                                        )
                                        self.proposals.insert(0, prop)
                                        events_emitted.append(f"PROPOSAL:{symbol}")
                                    else:
                                        conf = round(0.68 + self.rng.random() * 0.15, 2)
                                        verdict = AIReviewVerdict.VETO.value
                                        outcome = ReviewOutcome.BLOCKED.value
                                        regime = "extended_momentum"
                                        warnings = ["Short-term extension near resistance; vetoed"]

                                    self.reviews.insert(
                                        0,
                                        SimAIReview(
                                            id=f"rev-{uuid.uuid4().hex[:6]}",
                                            symbol=symbol,
                                            timeframe="15m",
                                            candidate_action="ENTER_LONG",
                                            verdict=verdict,
                                            outcome=outcome,
                                            confidence=conf,
                                            market_regime=regime,
                                            model="o3-mini (paper-sim)",
                                            latency_ms=int(310 + self.rng.random() * 240),
                                            reasoning=list(sig.get("reasons", [])),
                                            warnings=warnings,
                                            created_at=datetime.now(UTC),
                                        ),
                                    )
                                    del self.reviews[40:]

                # Check open positions against simulated SL/TP levels
                for pos in self.positions:
                    if pos.status != "OPEN":
                        continue
                    last_c = self.candles[(pos.symbol, "15m")][-1]
                    low_val = Decimal(str(last_c.low))
                    high_val = Decimal(str(last_c.high))
                    if low_val <= pos.stop_loss:
                        pos.status = "CLOSED_SL"
                        pos.exit_price = pos.stop_loss
                        pos.closed_at = datetime.now(UTC)
                        pos.realized_pnl = ((pos.stop_loss - pos.entry_price) * pos.quantity).quantize(Decimal("0.01"))
                        self.realized_pnl += pos.realized_pnl
                        events_emitted.append(f"SL_EXIT:{pos.symbol}")
                        self._append_audit(
                            action="POSITION_CLOSED_STOP_LOSS",
                            actor="RISK_ENGINE",
                            severity="WARNING",
                            summary=f"{pos.symbol} stop-loss triggered @ ${pos.stop_loss} (PnL ${pos.realized_pnl})",
                            details={"position_id": pos.id, "realized_pnl": str(pos.realized_pnl)},
                        )
                    elif high_val >= pos.take_profit:
                        pos.status = "CLOSED_TP"
                        pos.exit_price = pos.take_profit
                        pos.closed_at = datetime.now(UTC)
                        pos.realized_pnl = ((pos.take_profit - pos.entry_price) * pos.quantity).quantize(
                            Decimal("0.01")
                        )
                        self.realized_pnl += pos.realized_pnl
                        events_emitted.append(f"TP_EXIT:{pos.symbol}")
                        self._append_audit(
                            action="POSITION_CLOSED_TAKE_PROFIT",
                            actor="STRATEGY_ENGINE",
                            severity="INFO",
                            summary=f"{pos.symbol} take-profit reached @ ${pos.take_profit} (PnL +${pos.realized_pnl})",
                            details={"position_id": pos.id, "realized_pnl": str(pos.realized_pnl)},
                        )

                # Update peak equity and enforce automatic drawdown kill switch
                dd = self._total_drawdown_pct()
                if dd >= Decimal(str(self.settings.max_total_drawdown_pct)) and not self.kill_switch_active:
                    self.kill_switch_active = True
                    self.kill_switch_reason = f"Automatic total drawdown breach ({dd}%)"
                    self.kill_switch_actor = "RISK_ENGINE"
                    self.kill_switch_updated_at = datetime.now(UTC)
                    events_emitted.append("AUTO_KILL_SWITCH")
                    self._append_audit(
                        action="KILL_SWITCH_AUTO_ACTIVATED",
                        actor="RISK_ENGINE",
                        severity="CRITICAL",
                        summary=f"Total drawdown reached {dd}% (>= {self.settings.max_total_drawdown_pct}%); Kill Switch engaged",
                        details={"drawdown_pct": float(dd)},
                    )

            self.reconciliation_report = self._compute_reconciliation(record_audit=False)
            self._append_audit(
                action="SIMULATION_TICK",
                actor="OPERATOR",
                severity="INFO",
                summary=f"Advanced simulated market by {clamped_steps} candle step(s) (tick #{self.tick_count})",
                details={
                    "steps": clamped_steps,
                    "tick_count": self.tick_count,
                    "focus_symbol": focus_symbol,
                    "events": events_emitted,
                },
            )
            return {
                "tick_count": self.tick_count,
                "steps_applied": clamped_steps,
                "events": events_emitted,
                "overview": self.get_overview(),
            }

    async def run_reconciliation(self, operator_id: str) -> dict[str, Any]:
        async with self._lock:
            self.reconciliation_report = self._compute_reconciliation(record_audit=True, actor=operator_id)
            return {
                "status": self.reconciliation_report.status,
                "last_run_at": self.reconciliation_report.last_run_at.isoformat(),
                "checked_assets": self.reconciliation_report.checked_assets,
                "balance_mismatches": self.reconciliation_report.balance_mismatches,
                "orphan_orders": self.reconciliation_report.orphan_orders,
                "missing_local_records": self.reconciliation_report.missing_local_records,
                "total_runs": self.reconciliation_report.total_runs,
                "exchange_balances": self.reconciliation_report.exchange_balances,
            }

    async def apply_public_prices(
        self,
        prices: dict[str, Decimal],
        operator_id: str = "OPERATOR",
    ) -> dict[str, Any]:
        """
        Synchronize latest read-only public Binance spot prices into the Paper Simulation ledger.

        Scales each symbol's candle history proportionally so charts, EMAs, ATRs, and mark-to-market
        positions align smoothly with live public market prices while keeping `LIVE_TRADING_ENABLED=false`.
        """
        applied: dict[str, float] = {}
        async with self._lock:
            for symbol, live_price in prices.items():
                norm_symbol = symbol.upper()
                if norm_symbol not in SYMBOL_PROFILES or live_price <= 0:
                    continue
                profile = SYMBOL_PROFILES[norm_symbol]
                current_ref = Decimal(str(self.candles[(norm_symbol, "15m")][-1].close))
                if current_ref <= 0:
                    continue
                ratio = live_price / current_ref

                for tf in SUPPORTED_TIMEFRAMES:
                    for candle in self.candles[(norm_symbol, tf)]:
                        candle.open = _quantize_price(Decimal(str(candle.open)) * ratio, profile.price_precision)  # type: ignore[assignment]
                        candle.high = _quantize_price(Decimal(str(candle.high)) * ratio, profile.price_precision)  # type: ignore[assignment]
                        candle.low = _quantize_price(Decimal(str(candle.low)) * ratio, profile.price_precision)  # type: ignore[assignment]
                        candle.close = _quantize_price(Decimal(str(candle.close)) * ratio, profile.price_precision)  # type: ignore[assignment]
                    # Pin latest bar close exactly to the live public price
                    last_bar = self.candles[(norm_symbol, tf)][-1]
                    exact_price = _quantize_price(live_price, profile.price_precision)
                    last_bar.close = exact_price  # type: ignore[assignment]
                    if Decimal(str(last_bar.high)) < exact_price:
                        last_bar.high = exact_price  # type: ignore[assignment]
                    if Decimal(str(last_bar.low)) > exact_price:
                        last_bar.low = exact_price  # type: ignore[assignment]
                    last_bar.source = "binance_public_paper"  # type: ignore[assignment]
                    self._refresh_signal_cache(norm_symbol, tf)

                for pos in self.positions:
                    if pos.symbol == norm_symbol and pos.status == "OPEN":
                        pos.entry_price = _quantize_price(pos.entry_price * ratio, profile.price_precision)
                        pos.stop_loss = _quantize_price(pos.stop_loss * ratio, profile.price_precision)
                        pos.take_profit = _quantize_price(pos.take_profit * ratio, profile.price_precision)

                applied[norm_symbol] = float(_quantize_price(live_price, profile.price_precision))

            self.reconciliation_report = self._compute_reconciliation(record_audit=False)
            self._append_audit(
                action="PUBLIC_PRICES_SYNCED",
                actor=operator_id,
                severity="INFO",
                summary=f"Synchronized read-only public Binance spot prices ({', '.join(f'{k}=${v:,.2f}' for k, v in applied.items())})",
                details={"prices": applied, "live_trading_enabled": False},
            )
            return {
                "status": "synced",
                "synced": True,
                "live_trading_enabled": False,
                "prices": applied,
                "overview": self.get_overview(),
            }

    async def reset(self, operator_id: str = "OPERATOR") -> dict[str, Any]:
        async with self._lock:
            self._reset_state()
            self._append_audit(
                action="SIMULATION_RESET",
                actor=operator_id,
                severity="INFO",
                summary="Paper simulation state reset to clean deterministic baseline",
                details={"seed": self.base_seed},
            )
            return self.get_overview()


_demo_engine: DemoSimulationEngine | None = None


def get_demo_engine() -> DemoSimulationEngine:
    global _demo_engine
    if _demo_engine is None:
        _demo_engine = DemoSimulationEngine()
    return _demo_engine


def reset_demo_engine() -> DemoSimulationEngine:
    global _demo_engine
    _demo_engine = DemoSimulationEngine()
    return _demo_engine
