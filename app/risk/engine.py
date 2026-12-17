from decimal import Decimal
from typing import cast

from app.config.settings import settings
from app.risk.schemas import ReviewedSignalContext, RiskEvaluationResult
from app.strategy.schemas import CandidateAction


class RiskEngine:
    """
    Deterministic rule engine for risk evaluation.
    Takes pre-fetched state and returns a RiskEvaluationResult.
    Does NOT perform I/O or persist data.
    """
    def __init__(
        self,
        max_risk_per_trade_pct: Decimal | None = None,
        max_daily_loss_pct: Decimal | None = None,
        max_total_drawdown_pct: Decimal | None = None,
        stop_atr_multiplier: Decimal | None = None,
        target_reward_risk_ratio: Decimal | None = None
    ):
        self.max_risk_per_trade_pct = max_risk_per_trade_pct if max_risk_per_trade_pct is not None else Decimal(str(settings.risk_per_trade_pct))
        self.max_daily_loss_pct = max_daily_loss_pct if max_daily_loss_pct is not None else Decimal(str(settings.max_daily_loss_pct))
        self.max_total_drawdown_pct = max_total_drawdown_pct if max_total_drawdown_pct is not None else Decimal(str(settings.max_total_drawdown_pct))
        self.stop_atr_multiplier = stop_atr_multiplier if stop_atr_multiplier is not None else Decimal(str(settings.stop_atr_multiplier))
        self.target_reward_risk_ratio = target_reward_risk_ratio if target_reward_risk_ratio is not None else Decimal(str(settings.target_reward_risk_ratio))
        self.version = "1.1.0"

    @property
    def config_hash(self) -> str:
        # In a real system, use canonical hashing
        import hashlib
        config = f"{self.version}_{self.max_risk_per_trade_pct}_{self.max_daily_loss_pct}_{self.max_total_drawdown_pct}_{self.stop_atr_multiplier}"
        return hashlib.sha256(config.encode()).hexdigest()

    def evaluate(self, context: ReviewedSignalContext) -> RiskEvaluationResult:
        # 1. System State Checks
        if context.bot_state.paused:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Bot is paused")
            
        # 2. Equity Validation & Drawdown Checks
        if context.portfolio.starting_equity <= 0:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Invalid starting equity (<= 0)")
        if context.portfolio.peak_equity <= 0:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Invalid peak equity (<= 0)")
            
        starting_equity = Decimal(str(context.portfolio.starting_equity))
        peak_equity = Decimal(str(context.portfolio.peak_equity))
        current_equity = Decimal(str(context.portfolio.current_equity))

        daily_loss_pct: Decimal = max(
            Decimal("0"),
            (starting_equity - current_equity) / starting_equity * Decimal("100"),
        )
        if daily_loss_pct >= self.max_daily_loss_pct:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Max daily loss exceeded (Daily Lock)")

        drawdown_pct: Decimal = max(
            Decimal("0"),
            (peak_equity - current_equity) / peak_equity * Decimal("100"),
        )
        if drawdown_pct >= self.max_total_drawdown_pct:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Max total drawdown exceeded (Kill Switch)")
                
        # 3. Market State Checks
        if context.exchange_rules.tradable_status != "TRADING":
            return RiskEvaluationResult(is_approved=False, rejection_reason="Market is not in TRADING state")
            
        # We only create proposals for ENTER_LONG in Phase 4
        if context.candidate.action != CandidateAction.ENTER_LONG:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Only ENTER_LONG generates trade proposals")

        # 4. Extract Execution Context (Entry Price)
        payload = context.market_context.payload
        entry_price_str = payload.get("close")
        if not entry_price_str:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Missing entry price in market context")
            
        entry_price = Decimal(str(entry_price_str))
        if entry_price <= 0:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Invalid entry price")
            
        # 5. Position Sizing & Stop Loss
        atr_str = payload.get("atr14")
        if not atr_str:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Missing ATR in market context for stop loss")
            
        atr = Decimal(str(atr_str))
        if atr <= 0:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Invalid ATR for stop loss")
            
        # ATR-based Stop Loss
        stop_loss_price = entry_price - (atr * self.stop_atr_multiplier)
        if stop_loss_price <= 0:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Stop loss calculated below zero")
            
        # Take profit calculation
        take_profit_price = entry_price + (entry_price - stop_loss_price) * self.target_reward_risk_ratio
        
        # Risk amount allowed per trade (risk_per_trade_pct is e.g. 0.25 meaning 0.25%)
        max_risk_amount = context.portfolio.current_equity * (self.max_risk_per_trade_pct / Decimal("100"))
        
        # Risk per unit
        risk_per_unit = entry_price - stop_loss_price
        if risk_per_unit <= 0:
            return RiskEvaluationResult(is_approved=False, rejection_reason="Calculated stop loss >= entry price")
            
        raw_quantity = max_risk_amount / risk_per_unit
        
        # Apply exchange rules to quantity
        min_qty = cast(Decimal | None, context.exchange_rules.minimum_quantity) or Decimal("0")
        max_qty = cast(Decimal | None, context.exchange_rules.maximum_quantity) or Decimal("999999999")
        qty_step = cast(Decimal | None, context.exchange_rules.limit_quantity_step) or Decimal("1")
        
        # Quantize quantity
        adjusted_quantity = (raw_quantity // qty_step) * qty_step
        
        if adjusted_quantity < min_qty:
            return RiskEvaluationResult(
                is_approved=False, 
                rejection_reason=f"Calculated quantity {adjusted_quantity} below minimum {min_qty}"
            )
            
        if adjusted_quantity > max_qty:
            adjusted_quantity = max_qty  # type: ignore[assignment]
            
        notional = adjusted_quantity * entry_price
        min_notional = cast(Decimal | None, context.exchange_rules.minimum_notional) or Decimal("0")
        if notional < min_notional:
            return RiskEvaluationResult(
                is_approved=False,
                rejection_reason=f"Notional value {notional} below minimum {min_notional}"
            )
            
        actual_risk_amount = adjusted_quantity * risk_per_unit
        
        return RiskEvaluationResult(
            is_approved=True,
            adjusted_quantity=adjusted_quantity,  # type: ignore[arg-type]
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            risk_amount=actual_risk_amount  # type: ignore[arg-type]
        )
