"""
Historical Backtesting Engine.

Reuses 100% of the production `IndicatorEngine`, `StrategyRegistry` / `StrategyEngine`,
and `RiskEngine` on closed historical OHLCV bars (deterministic offline synthetic series
or read-only Binance public klines) with `Decimal` accounting and zero lookahead bias.
"""

from __future__ import annotations

import hashlib
import math
import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Any, Literal, cast

from pydantic import BaseModel, Field, model_validator

from app.ai.schemas import AIReviewerOutput
from app.config.settings import Settings, get_settings
from app.core.metrics import get_default_metrics
from app.demo.simulator import SYMBOL_PROFILES, SymbolProfile
from app.indicators.engine import IndicatorEngine
from app.market_data.interval import get_interval_start, parse_timeframe_to_timedelta
from app.market_data.public_feed import PublicFeedError, PublicMarketDataClient
from app.models.bot import BotState, DailyRiskState
from app.models.market import Candle, MarketSnapshot
from app.models.risk import ExchangeRuleSnapshot, MarketExecutionContext, PortfolioSnapshot
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext
from app.strategy.registry import StrategyParams, strategy_registry
from app.strategy.schemas import AIReviewVerdict, CandidateAction, PositionContext

_PERIODS_PER_YEAR: dict[str, float] = {
    "1m": 525_600.0,
    "5m": 105_120.0,
    "15m": 35_040.0,
    "30m": 17_520.0,
    "1h": 8_760.0,
    "2h": 4_380.0,
    "4h": 2_190.0,
    "1d": 365.0,
}


def _q(value: Decimal, places: int = 2) -> Decimal:
    step = Decimal("1").scaleb(-places)
    return value.quantize(step, rounding=ROUND_DOWN)


class BacktestRequest(BaseModel):
    symbol: str = Field(default="BTCUSDT", min_length=4, max_length=20)
    timeframe: str = Field(default="1h")
    bars: int = Field(default=300, ge=80, le=1000)
    source: Literal["synthetic", "public"] = Field(default="synthetic")
    fallback_to_synthetic: bool = Field(default=True)
    strategy_name: str = Field(default="ema_rsi_trend")
    initial_equity: Decimal = Field(default=Decimal("25000.00"), gt=Decimal("100"))
    risk_per_trade_pct: Decimal = Field(default=Decimal("0.25"), gt=Decimal("0"), le=Decimal("5.0"))
    fee_bps: Decimal = Field(default=Decimal("10"), ge=Decimal("0"), le=Decimal("100"))
    ema_fast: int = Field(default=20, ge=2, le=100)
    ema_slow: int = Field(default=50, ge=5, le=250)
    rsi_min: Decimal = Field(default=Decimal("50"), ge=Decimal("1"), le=Decimal("99"))
    rsi_max: Decimal = Field(default=Decimal("68"), ge=Decimal("1"), le=Decimal("99"))
    stop_atr_mult: Decimal = Field(default=Decimal("1.5"), gt=Decimal("0"), le=Decimal("10"))
    target_rr: Decimal = Field(default=Decimal("2.0"), gt=Decimal("0.5"), le=Decimal("10"))
    seed: int = Field(default=20261217)

    @model_validator(mode="after")
    def validate_params(self) -> BacktestRequest:
        self.symbol = self.symbol.strip().upper()
        if self.timeframe not in _PERIODS_PER_YEAR:
            raise ValueError(
                f"Unsupported timeframe '{self.timeframe}'. Supported: {', '.join(_PERIODS_PER_YEAR)}"
            )
        if self.ema_fast >= self.ema_slow:
            raise ValueError("ema_fast must be strictly less than ema_slow")
        if self.rsi_min >= self.rsi_max:
            raise ValueError("rsi_min must be strictly less than rsi_max")
        if self.bars <= self.ema_slow + 10:
            raise ValueError("bars must exceed ema_slow + 10 for indicator warmup")
        return self


class BacktestTrade(BaseModel):
    trade_id: int
    symbol: str
    side: str
    entry_time: str
    exit_time: str
    entry_price: Decimal
    exit_price: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    quantity: Decimal
    gross_pnl: Decimal
    fees: Decimal
    net_pnl: Decimal
    return_pct: Decimal
    r_multiple: Decimal
    exit_reason: str
    bars_held: int


class EquityPoint(BaseModel):
    timestamp: str
    equity: Decimal
    drawdown_pct: Decimal
    price: Decimal


class BacktestMetrics(BaseModel):
    initial_equity: Decimal
    final_equity: Decimal
    net_pnl: Decimal
    total_return_pct: Decimal
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: Decimal
    profit_factor: Decimal
    max_drawdown_pct: Decimal
    sharpe_ratio: Decimal
    expectancy: Decimal
    avg_r_multiple: Decimal
    total_fees: Decimal


class BacktestResult(BaseModel):
    symbol: str
    timeframe: str
    strategy_name: str
    source_requested: str
    source_used: str
    bars_loaded: int
    warning: str | None = None
    params: dict[str, Any]
    metrics: BacktestMetrics
    equity_curve: list[EquityPoint]
    trades: list[BacktestTrade]


def _profile_for_symbol(symbol: str) -> SymbolProfile:
    if symbol in SYMBOL_PROFILES:
        return SYMBOL_PROFILES[symbol]
    return SymbolProfile(
        symbol=symbol,
        base_asset=symbol[:-4] if symbol.endswith("USDT") else symbol[:3],
        quote_asset="USDT",
        base_price=Decimal("100.00"),
        volatility=0.006,
        base_volume=5000.0,
        price_precision=2,
        qty_step=Decimal("0.01"),
        min_qty=Decimal("0.01"),
        min_notional=Decimal("10.00"),
        seed_offset=sum(ord(ch) for ch in symbol) % 997,
    )


def generate_synthetic_candles(
    symbol: str = "BTCUSDT",
    timeframe: str = "1h",
    bars: int = 300,
    seed: int = 20261217,
) -> list[Candle]:
    """
    Generate deterministic multi-regime closed OHLCV candles for offline-safe backtesting.

    Alternates structured accumulation, constructive trend legs, pullbacks, and
    distribution cycles so deterministic trend/momentum rules experience both
    winning trends and stopped-out reversals.
    """
    norm_symbol = symbol.strip().upper()
    profile = _profile_for_symbol(norm_symbol)
    delta = parse_timeframe_to_timedelta(timeframe)
    tf_scale = math.sqrt(delta.total_seconds() / 3600.0)
    rng = random.Random(seed + profile.seed_offset + int(delta.total_seconds()))

    anchor_now = datetime(2026, 12, 17, 0, 0, tzinfo=UTC)
    latest_open = get_interval_start(anchor_now, timeframe) - delta
    first_open = latest_open - delta * (bars - 1)

    price = float(profile.base_price) * 0.90
    candles: list[Candle] = []

    for idx in range(bars):
        open_time = first_open + delta * idx
        close_time = open_time + delta - timedelta(milliseconds=1)

        # Deterministic 72-bar macro cycle: accumulation -> rally -> consolidation -> pullback
        phase = idx % 72
        if phase < 16:
            drift = 0.0001
            vol_bias = 0.85
        elif phase < 42:
            drift = 0.0022
            vol_bias = 1.32
        elif phase < 56:
            drift = -0.0019
            vol_bias = 1.05
        else:
            drift = 0.0014
            vol_bias = 1.24

        # Periodic shallow dip inside rallies so RSI visits [50, 68] repeatedly
        osc = math.sin(idx * 0.42) * 0.0038
        shock = rng.gauss(drift + osc, profile.volatility * max(0.8, min(tf_scale, 2.0)))

        open_p = price
        close_p = max(open_p * (1.0 + shock), float(profile.base_price) * 0.35)
        wick_up = abs(rng.gauss(0.0, profile.volatility * 0.75 * max(0.8, min(tf_scale, 1.8))))
        wick_dn = abs(rng.gauss(0.0, profile.volatility * 0.75 * max(0.8, min(tf_scale, 1.8))))
        high_p = max(open_p, close_p) * (1.0 + wick_up)
        low_p = min(open_p, close_p) * max(0.94, 1.0 - wick_dn)

        vol_mult = vol_bias * (0.70 + rng.random() * 0.80)
        if close_p > open_p and phase in range(18, 42):
            vol_mult *= 1.18
        vol = profile.base_volume * max(0.5, tf_scale) * vol_mult

        candles.append(
            Candle(
                exchange="binance_synthetic",
                symbol=norm_symbol,
                timeframe=timeframe,
                open_time=open_time,
                close_time=close_time,
                open=_q(Decimal(str(open_p)), profile.price_precision),
                high=_q(Decimal(str(high_p)), profile.price_precision),
                low=_q(Decimal(str(low_p)), profile.price_precision),
                close=_q(Decimal(str(close_p)), profile.price_precision),
                volume=Decimal(str(round(vol, 4))),
                quote_volume=Decimal(str(round(vol * close_p, 2))),
                trade_count=int(240 + vol_mult * 400),
                is_closed=True,
                source="synthetic_backtest",
                received_at=close_time,
                created_at=close_time,
                updated_at=close_time,
            )
        )
        price = close_p

    return candles


class BacktestEngine:
    """Historical backtester wired directly into IndicatorEngine, StrategyRegistry, and RiskEngine."""

    def __init__(
        self,
        settings: Settings | None = None,
        public_client: PublicMarketDataClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.public_client = public_client or PublicMarketDataClient()

    async def run(self, request: BacktestRequest) -> BacktestResult:
        """Load candles from the requested source and execute the deterministic backtest."""
        source_used: str = request.source
        warning: str | None = None

        if request.source == "public":
            try:
                candles = await self.public_client.fetch_klines(
                    symbol=request.symbol,
                    interval=request.timeframe,
                    limit=request.bars,
                )
            except PublicFeedError as exc:
                if not request.fallback_to_synthetic:
                    raise
                source_used = "synthetic_fallback"
                warning = f"Public Binance API unreachable ({exc}); ran deterministic synthetic candles instead."
                candles = generate_synthetic_candles(
                    symbol=request.symbol,
                    timeframe=request.timeframe,
                    bars=request.bars,
                    seed=request.seed,
                )
        else:
            candles = generate_synthetic_candles(
                symbol=request.symbol,
                timeframe=request.timeframe,
                bars=request.bars,
                seed=request.seed,
            )

        result = self.run_on_candles(
            candles=candles,
            request=request,
            source_used=source_used,
            warning=warning,
        )
        get_default_metrics().increment_counter(
            "btb_backtests_executed_total",
            tags={"symbol": request.symbol, "source": source_used},
        )
        return result

    def run_on_candles(
        self,
        candles: list[Candle],
        request: BacktestRequest,
        source_used: str = "synthetic",
        warning: str | None = None,
    ) -> BacktestResult:
        """Run deterministic bar-by-bar simulation on an explicit list of closed candles."""
        if len(candles) <= request.ema_slow:
            raise ValueError(
                f"Insufficient candles ({len(candles)}) for ema_slow={request.ema_slow}"
            )

        profile = _profile_for_symbol(request.symbol)
        strategy_params = StrategyParams(
            ema_fast=request.ema_fast,
            ema_slow=request.ema_slow,
            rsi_min=request.rsi_min,
            rsi_max=request.rsi_max,
            stop_atr_mult=request.stop_atr_mult,
            target_rr=request.target_rr,
            stale_tolerance_seconds=86400,
        )
        strategy = strategy_registry.create(request.strategy_name, strategy_params)
        indicator_engine = IndicatorEngine(
            ema_fast_period=request.ema_fast,
            ema_slow_period=request.ema_slow,
        )
        risk_engine = RiskEngine(
            max_risk_per_trade_pct=request.risk_per_trade_pct,
            max_daily_loss_pct=Decimal(str(self.settings.max_daily_loss_pct)),
            max_total_drawdown_pct=Decimal(str(self.settings.max_total_drawdown_pct)),
            stop_atr_multiplier=request.stop_atr_mult,
            target_reward_risk_ratio=request.target_rr,
        )

        fee_rate = request.fee_bps / Decimal("10000")
        max_pos_pct = Decimal(str(self.settings.max_position_value_pct)) / Decimal("100")

        cash = request.initial_equity
        peak_equity = request.initial_equity
        max_drawdown_pct = Decimal("0.00")
        realized_pnl_total = Decimal("0.00")
        total_fees = Decimal("0.00")

        # Open position state
        open_pos: dict[str, Any] | None = None
        trades: list[BacktestTrade] = []
        equity_curve: list[EquityPoint] = []
        bar_returns: list[float] = []
        prev_equity_float = float(request.initial_equity)

        # Daily tracking for RiskEngine daily loss lock
        current_day = ""
        day_start_equity = request.initial_equity

        def _close_position(
            pos: dict[str, Any],
            exit_price: Decimal,
            exit_time: datetime,
            exit_bar_idx: int,
            reason: str,
        ) -> None:
            nonlocal cash, realized_pnl_total, total_fees
            qty: Decimal = pos["quantity"]
            entry_price: Decimal = pos["entry_price"]
            stop_loss: Decimal = pos["stop_loss"]
            take_profit: Decimal = pos["take_profit"]
            entry_fee: Decimal = pos["entry_fee"]

            exit_notional = qty * exit_price
            exit_fee = exit_notional * fee_rate
            gross_pnl = (exit_price - entry_price) * qty
            trade_fees = entry_fee + exit_fee
            net_pnl = gross_pnl - trade_fees

            cash += exit_notional - exit_fee
            realized_pnl_total += net_pnl
            total_fees += exit_fee

            initial_risk = max((entry_price - stop_loss) * qty, Decimal("0.0001"))
            r_mult = net_pnl / initial_risk
            entry_notional = max(entry_price * qty, Decimal("0.0001"))
            ret_pct = (net_pnl / entry_notional) * Decimal("100")

            trades.append(
                BacktestTrade(
                    trade_id=len(trades) + 1,
                    symbol=request.symbol,
                    side="LONG",
                    entry_time=pos["entry_time"].isoformat(),
                    exit_time=exit_time.isoformat(),
                    entry_price=_q(entry_price, profile.price_precision),
                    exit_price=_q(exit_price, profile.price_precision),
                    stop_loss=_q(stop_loss, profile.price_precision),
                    take_profit=_q(take_profit, profile.price_precision),
                    quantity=qty,
                    gross_pnl=_q(gross_pnl, 2),
                    fees=_q(trade_fees, 2),
                    net_pnl=_q(net_pnl, 2),
                    return_pct=_q(ret_pct, 2),
                    r_multiple=_q(r_mult, 2),
                    exit_reason=reason,
                    bars_held=max(1, exit_bar_idx - int(pos["entry_idx"])),
                )
            )

        for idx, candle in enumerate(candles):
            close_time = cast(datetime, candle.close_time)
            bar_day = close_time.strftime("%Y-%m-%d")
            close_price = Decimal(str(candle.close))
            low_price = Decimal(str(candle.low))
            high_price = Decimal(str(candle.high))

            # Update daily reference equity on UTC day rollover
            if bar_day != current_day:
                current_day = bar_day
                mark_val = (
                    open_pos["quantity"] * close_price if open_pos is not None else Decimal("0")
                )
                day_start_equity = max(cash + mark_val, Decimal("1"))

            # 1. Check intrabar Stop-Loss / Take-Profit on open position
            if open_pos is not None:
                if low_price <= open_pos["stop_loss"]:
                    _close_position(open_pos, open_pos["stop_loss"], close_time, idx, "STOP_LOSS")
                    open_pos = None
                elif high_price >= open_pos["take_profit"]:
                    _close_position(open_pos, open_pos["take_profit"], close_time, idx, "TAKE_PROFIT")
                    open_pos = None

            # 2. Evaluate IndicatorEngine + Strategy + RiskEngine once warmup bars exist
            if idx + 1 >= request.ema_slow:
                window = candles[: idx + 1]
                snap = indicator_engine.calculate(window, request.timeframe)
                if snap is not None and snap.warmup_complete:
                    ms = MarketSnapshot(
                        id=uuid.uuid4(),
                        exchange=snap.exchange,
                        symbol=snap.symbol,
                        timeframe=snap.timeframe,
                        candle_close_time=snap.candle_close_time,
                        indicator_version=snap.indicator_version,
                        input_hash=snap.input_hash,
                        source_candle_updated_at=snap.source_candle_updated_at,
                        calculation_revision=1,
                        close=snap.close,
                        volume=snap.volume,
                        ema20=snap.ema20,
                        ema50=snap.ema50,
                        rsi14=snap.rsi14,
                        atr14=snap.atr14,
                        volume_sma20=snap.volume_sma20,
                        warmup_complete=snap.warmup_complete,
                        data_quality_flags=snap.data_quality_flags,
                    )

                    pos_ctx = (
                        PositionContext(
                            is_open=True,
                            entry_price=open_pos["entry_price"],
                            quantity=open_pos["quantity"],
                            side="LONG",
                        )
                        if open_pos is not None
                        else PositionContext(is_open=False)
                    )
                    candidate = strategy.evaluate(
                        snapshot=ms,
                        position=pos_ctx,
                        evaluation_time=close_time + timedelta(seconds=1),
                    )

                    if open_pos is not None and candidate.action == CandidateAction.EXIT:
                        _close_position(open_pos, close_price, close_time, idx, "STRATEGY_EXIT")
                        open_pos = None
                    elif (
                        open_pos is None
                        and candidate.action == CandidateAction.ENTER_LONG
                        and snap.atr14 is not None
                    ):
                        current_eq = cash
                        portfolio = PortfolioSnapshot(
                            account_reference="backtest",
                            starting_equity=day_start_equity,
                            current_equity=current_eq,
                            peak_equity=max(peak_equity, current_eq),
                            realized_pnl=realized_pnl_total,
                            unrealized_pnl=Decimal("0"),
                        )
                        rules = ExchangeRuleSnapshot(
                            exchange="binance_backtest",
                            symbol=request.symbol,
                            tradable_status="TRADING",
                            limit_quantity_step=profile.qty_step,
                            minimum_quantity=profile.min_qty,
                            maximum_quantity=Decimal("1000000"),
                            minimum_notional=profile.min_notional,
                        )
                        daily_state = DailyRiskState(
                            account_reference="backtest",
                            exchange="binance_backtest",
                            trading_day_utc=bar_day,
                        )
                        market_ctx = MarketExecutionContext(
                            payload={"close": str(close_price), "atr14": str(snap.atr14)},
                            context_hash=hashlib.sha256(
                                f"{request.symbol}:{close_time.isoformat()}:{close_price}".encode()
                            ).hexdigest(),
                        )
                        reviewed_ctx = ReviewedSignalContext(
                            candidate=candidate,
                            ai_output=AIReviewerOutput(
                                verdict=AIReviewVerdict.CONFIRM,
                                confidence=1.0,
                                reasoning=["Backtest deterministic strategy signal"],
                                market_regime="backtest",
                                warnings=[],
                            ),
                            portfolio=portfolio,
                            exchange_rules=rules,
                            daily_state=daily_state,
                            bot_state=BotState(paused=False),
                            market_context=market_ctx,
                        )
                        risk_res = risk_engine.evaluate(reviewed_ctx)
                        if (
                            risk_res.is_approved
                            and risk_res.adjusted_quantity is not None
                            and risk_res.stop_loss_price is not None
                            and risk_res.take_profit_price is not None
                        ):
                            qty = risk_res.adjusted_quantity
                            # Enforce max_position_value_pct cap and available cash
                            max_notional = min(current_eq * max_pos_pct, cash / (Decimal("1") + fee_rate))
                            max_cap_qty = (
                                (max_notional / close_price) // profile.qty_step
                            ) * profile.qty_step
                            qty = min(qty, max_cap_qty)

                            if qty >= profile.min_qty and (qty * close_price) >= profile.min_notional:
                                notional = qty * close_price
                                entry_fee = notional * fee_rate
                                if notional + entry_fee <= cash:
                                    cash -= notional + entry_fee
                                    total_fees += entry_fee
                                    open_pos = {
                                        "entry_idx": idx,
                                        "entry_time": close_time,
                                        "entry_price": close_price,
                                        "stop_loss": _q(risk_res.stop_loss_price, profile.price_precision),
                                        "take_profit": _q(risk_res.take_profit_price, profile.price_precision),
                                        "quantity": qty,
                                        "entry_fee": entry_fee,
                                    }

            # 3. Record equity curve & drawdown
            mark_equity = cash + (
                open_pos["quantity"] * close_price if open_pos is not None else Decimal("0")
            )
            if mark_equity > peak_equity:
                peak_equity = mark_equity
            dd_pct = (
                ((peak_equity - mark_equity) / peak_equity) * Decimal("100")
                if peak_equity > 0
                else Decimal("0")
            )
            if dd_pct > max_drawdown_pct:
                max_drawdown_pct = dd_pct

            eq_float = float(mark_equity)
            if idx > 0 and prev_equity_float > 0:
                bar_returns.append((eq_float - prev_equity_float) / prev_equity_float)
            prev_equity_float = eq_float

            equity_curve.append(
                EquityPoint(
                    timestamp=close_time.isoformat(),
                    equity=_q(mark_equity, 2),
                    drawdown_pct=_q(dd_pct, 2),
                    price=_q(close_price, profile.price_precision),
                )
            )

        # Close any residual open position at final bar close
        if open_pos is not None:
            last_candle = candles[-1]
            _close_position(
                open_pos,
                Decimal(str(last_candle.close)),
                cast(datetime, last_candle.close_time),
                len(candles) - 1,
                "END_OF_DATA",
            )
            open_pos = None
            if equity_curve:
                equity_curve[-1].equity = _q(cash, 2)

        final_equity = cash
        net_pnl = final_equity - request.initial_equity
        total_return_pct = (
            (net_pnl / request.initial_equity) * Decimal("100")
            if request.initial_equity > 0
            else Decimal("0")
        )

        total_trades = len(trades)
        winners = [t for t in trades if t.net_pnl > 0]
        losers = [t for t in trades if t.net_pnl <= 0]
        win_rate_pct = (
            (Decimal(len(winners)) / Decimal(total_trades)) * Decimal("100")
            if total_trades > 0
            else Decimal("0")
        )

        gross_profit = sum((t.net_pnl for t in winners), Decimal("0"))
        gross_loss = sum((abs(t.net_pnl) for t in losers), Decimal("0"))
        if gross_loss > 0:
            profit_factor = gross_profit / gross_loss
        elif gross_profit > 0:
            profit_factor = Decimal("99.99")
        else:
            profit_factor = Decimal("0.00")

        expectancy = (
            sum((t.net_pnl for t in trades), Decimal("0")) / Decimal(total_trades)
            if total_trades > 0
            else Decimal("0")
        )
        avg_r = (
            sum((t.r_multiple for t in trades), Decimal("0")) / Decimal(total_trades)
            if total_trades > 0
            else Decimal("0")
        )

        # Annualized Sharpe Ratio from per-bar equity returns
        sharpe_val = Decimal("0.00")
        if len(bar_returns) >= 2:
            mean_r = sum(bar_returns) / len(bar_returns)
            variance = sum((r - mean_r) ** 2 for r in bar_returns) / (len(bar_returns) - 1)
            std_r = math.sqrt(variance)
            if std_r > 1e-12:
                periods = _PERIODS_PER_YEAR.get(request.timeframe, 8760.0)
                sharpe_float = (mean_r / std_r) * math.sqrt(periods)
                sharpe_val = _q(Decimal(str(round(sharpe_float, 4))), 2)

        metrics = BacktestMetrics(
            initial_equity=_q(request.initial_equity, 2),
            final_equity=_q(final_equity, 2),
            net_pnl=_q(net_pnl, 2),
            total_return_pct=_q(total_return_pct, 2),
            total_trades=total_trades,
            winning_trades=len(winners),
            losing_trades=len(losers),
            win_rate_pct=_q(win_rate_pct, 2),
            profit_factor=_q(profit_factor, 2),
            max_drawdown_pct=_q(max_drawdown_pct, 2),
            sharpe_ratio=sharpe_val,
            expectancy=_q(expectancy, 2),
            avg_r_multiple=_q(avg_r, 2),
            total_fees=_q(total_fees, 2),
        )

        return BacktestResult(
            symbol=request.symbol,
            timeframe=request.timeframe,
            strategy_name=request.strategy_name,
            source_requested=request.source,
            source_used=source_used,
            bars_loaded=len(candles),
            warning=warning,
            params={
                "ema_fast": request.ema_fast,
                "ema_slow": request.ema_slow,
                "rsi_min": float(request.rsi_min),
                "rsi_max": float(request.rsi_max),
                "stop_atr_mult": float(request.stop_atr_mult),
                "target_rr": float(request.target_rr),
                "risk_per_trade_pct": float(request.risk_per_trade_pct),
                "fee_bps": float(request.fee_bps),
                "initial_equity": float(request.initial_equity),
            },
            metrics=metrics,
            equity_curve=equity_curve,
            trades=trades,
        )
