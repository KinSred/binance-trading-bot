import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base


class DailyRiskState(Base):
    __tablename__ = "daily_risk_states"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_reference = Column(String(100), nullable=False)
    exchange = Column(String(50), nullable=False)
    trading_day_utc = Column(String(10), nullable=False) # e.g. "2026-07-22"
    
    version = Column(Integer, nullable=False, default=1)
    
    finalized_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    __table_args__ = (
        UniqueConstraint("account_reference", "exchange", "trading_day_utc", name="uq_daily_risk_state"),
    )


class BotState(Base):
    """
    Persistent bot pause/resume status.
    """
    __tablename__ = "bot_states"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    paused = Column(Boolean, nullable=False, default=False)
    pause_reason = Column(String(200), nullable=True)
    paused_by = Column(String(100), nullable=True)
    paused_at = Column(DateTime(timezone=True), nullable=True)
    
    resumed_by = Column(String(100), nullable=True)
    resumed_at = Column(DateTime(timezone=True), nullable=True)
    
    version = Column(Integer, nullable=False, default=1)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class KillSwitchState(Base):
    """
    Persistent kill switch status.
    """
    __tablename__ = "kill_switch_states"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    active = Column(Boolean, nullable=False, default=False)
    
    version = Column(Integer, nullable=False, default=1)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

class KillSwitchEvent(Base):
    """
    Records activations and manual resets of the kill switch.
    """
    __tablename__ = "kill_switch_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    event_type = Column(String(30), nullable=False) # ACTIVATED, RESET
    
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    reason = Column(String(200), nullable=False)
    operator_id = Column(String(100), nullable=False)
    source_risk_decision_id = Column(UUID(as_uuid=True), ForeignKey("risk_decisions.id"), nullable=True)
