import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Column, DateTime, Integer, String
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base


class OutboxEvent(Base):
    """
    Transactional outbox pattern for reliable domain event publishing.
    """
    __tablename__ = "outbox_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    aggregate_type = Column(String(100), nullable=False)
    aggregate_id = Column(String(100), nullable=False)
    event_type = Column(String(100), nullable=False)
    schema_version = Column(String(50), nullable=False, default="1.0")
    
    payload = Column(JSON, nullable=False)
    correlation_id = Column(String(100), nullable=True)
    idempotency_key = Column(String(100), unique=True, index=True, nullable=False)
    
    status = Column(String(30), nullable=False, default="PENDING") # PENDING, PUBLISHED, FAILED
    attempt_count = Column(Integer, nullable=False, default=0)
    last_error = Column(String(500), nullable=True)
    
    available_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
