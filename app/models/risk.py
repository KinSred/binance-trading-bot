import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_reference = Column(String(100), nullable=False, index=True)
    starting_equity = Column(Numeric(20, 8), nullable=False)
    current_equity = Column(Numeric(20, 8), nullable=False)
    peak_equity = Column(Numeric(20, 8), nullable=False)
    realized_pnl = Column(Numeric(20, 8), nullable=False, default=0)
    unrealized_pnl = Column(Numeric(20, 8), nullable=False, default=0)
    
    version = Column(Integer, nullable=False, default=1)
    captured_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

class ExchangeRuleSnapshot(Base):
    __tablename__ = "exchange_rule_snapshots"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    exchange = Column(String(50), nullable=False)
    symbol = Column(String(20), nullable=False, index=True)
    
    limit_quantity_step = Column(Numeric(20, 8), nullable=True)
    market_quantity_step = Column(Numeric(20, 8), nullable=True)
    minimum_quantity = Column(Numeric(20, 8), nullable=True)
    market_minimum_quantity = Column(Numeric(20, 8), nullable=True)
    maximum_quantity = Column(Numeric(20, 8), nullable=True)
    market_maximum_quantity = Column(Numeric(20, 8), nullable=True)
    
    minimum_notional = Column(Numeric(20, 8), nullable=True)
    minimum_notional_applies_to_market = Column(Boolean, nullable=True)
    maximum_notional = Column(Numeric(20, 8), nullable=True)
    maximum_notional_applies_to_market = Column(Boolean, nullable=True)
    
    price_tick = Column(Numeric(20, 8), nullable=True)
    tradable_status = Column(String(50), nullable=True) # TRADING, BREAK, etc.
    
    source_version = Column(String(50), nullable=True)
    captured_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

class MarketExecutionContext(Base):
    __tablename__ = "market_execution_contexts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Could store best bid/ask, fee tiers, margin requirements, etc.
    payload = Column(JSON, nullable=False)
    context_hash = Column(String(64), nullable=False)
    captured_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

class RiskDecision(Base):
    """
    Immutable record of a Risk Engine evaluation outcome.
    """
    __tablename__ = "risk_decisions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reviewed_signal_id = Column(UUID(as_uuid=True), ForeignKey("ai_reviews.id"), nullable=False)
    
    portfolio_snapshot_id = Column(UUID(as_uuid=True), ForeignKey("portfolio_snapshots.id"), nullable=False)
    exchange_rule_snapshot_id = Column(UUID(as_uuid=True), ForeignKey("exchange_rule_snapshots.id"), nullable=False)
    market_execution_context_hash = Column(String(64), nullable=False)
    daily_risk_state_id = Column(UUID(as_uuid=True), ForeignKey("daily_risk_states.id"), nullable=False)
    
    risk_policy_version = Column(String(50), nullable=False)
    risk_config_hash = Column(String(64), nullable=False)
    
    outcome = Column(String(30), nullable=False) # ELIGIBLE, REJECTED, LOCKED, NO_ACTION
    rejection_reason = Column(String(200), nullable=True)
    
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
