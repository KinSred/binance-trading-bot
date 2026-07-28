from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, Numeric, String

from app.db.base import Base


class BalanceSnapshot(Base):
    __tablename__ = "balance_snapshots"
    id = Column(Integer, primary_key=True, index=True)
    asset = Column(String(20), index=True, nullable=False)
    free = Column(Numeric(20, 8), nullable=False)
    locked = Column(Numeric(20, 8), nullable=False)
    snapshot_time = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))



class AuditEvent(Base):
    __tablename__ = "audit_events"
    id = Column(Integer, primary_key=True, index=True)
    action = Column(String(50), nullable=False)
    user_id = Column(String(100), nullable=True)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SystemAlert(Base):
    __tablename__ = "system_alerts"
    id = Column(Integer, primary_key=True, index=True)
    severity = Column(String(20), nullable=False)  # INFO, WARNING, CRITICAL
    message = Column(String(500), nullable=False)
    details = Column(JSON, nullable=True)
    is_resolved = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

class IdempotencyKey(Base):
    """
    Used to deduplicate incoming webhook or websocket events.
    """
    __tablename__ = "idempotency_keys"
    idempotency_key = Column(String(100), primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
