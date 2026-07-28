import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AIReview(Base):
    __tablename__ = "ai_reviews"
    
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    strategy_candidate_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("strategy_candidates.id"), nullable=False, index=True)
    
    # Idempotency Fingerprint
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    model_config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    
    verdict: Mapped[str] = mapped_column(String(20), nullable=False) # CONFIRM, VETO, ABSTAIN
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reasoning: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    market_regime: Mapped[str] = mapped_column(String(50), nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

    __table_args__ = (
        UniqueConstraint(
            'strategy_candidate_id', 'input_hash', 'prompt_version', 'schema_version', 'model', 'model_config_hash',
            name='uq_ai_review_idempotency'
        ),
    )
