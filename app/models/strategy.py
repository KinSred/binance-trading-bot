import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.strategy.schemas import CandidateAction


class StrategyCandidate(Base):
    __tablename__ = "strategy_candidates"
    
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    market_snapshot_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("market_snapshots.id"), nullable=False, index=True)
    strategy_version: Mapped[str] = mapped_column(String(50), nullable=False)
    strategy_config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    supersedes_candidate_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("strategy_candidates.id"), nullable=True)
    
    action: Mapped[CandidateAction] = mapped_column(Enum(CandidateAction), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

    __table_args__ = (
        UniqueConstraint(
            'market_snapshot_id', 'strategy_version', 'strategy_config_hash',
            name='uq_strategy_candidate_revision'
        ),
    )
