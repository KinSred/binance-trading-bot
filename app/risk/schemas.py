import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from app.ai.schemas import AIReviewerOutput
from app.models.bot import BotState, DailyRiskState
from app.models.risk import ExchangeRuleSnapshot, MarketExecutionContext, PortfolioSnapshot
from app.strategy.schemas import StrategyCandidateDTO


class ReviewedSignalContext(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    candidate: StrategyCandidateDTO
    ai_output: AIReviewerOutput

    # Pre-fetched state passed by the Application Service
    portfolio: PortfolioSnapshot
    exchange_rules: ExchangeRuleSnapshot
    daily_state: DailyRiskState
    bot_state: BotState
    market_context: MarketExecutionContext
    reviewed_signal_id: uuid.UUID | None = None

class RiskEvaluationResult(BaseModel):
    is_approved: bool
    rejection_reason: str | None = None
    
    # If approved, these define the bounds for the Proposal
    adjusted_quantity: Decimal | None = None
    stop_loss_price: Decimal | None = None
    take_profit_price: Decimal | None = None
    risk_amount: Decimal | None = None
