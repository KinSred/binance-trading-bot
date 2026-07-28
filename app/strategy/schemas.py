import enum
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CandidateAction(enum.StrEnum):
    ENTER_LONG = "ENTER_LONG"
    EXIT = "EXIT"
    HOLD = "HOLD"

class AIReviewVerdict(enum.StrEnum):
    CONFIRM = "CONFIRM"
    VETO = "VETO"
    ABSTAIN = "ABSTAIN"

class ReviewOutcome(enum.StrEnum):
    PASSED = "PASSED"
    FAILED_CLOSED = "FAILED_CLOSED"
    BLOCKED = "BLOCKED"
    BYPASSED = "BYPASSED"

class PositionContext(BaseModel):
    """Immutable input representing current position state."""
    model_config = ConfigDict(frozen=True)
    
    is_open: bool
    entry_price: Decimal | None = None
    quantity: Decimal | None = None
    side: str | None = None

class StrategyCandidateDTO(BaseModel):
    """Data transfer object for strategy candidate."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    market_snapshot_id: UUID
    strategy_version: str
    strategy_config_hash: str
    input_hash: str
    supersedes_candidate_id: UUID | None
    
    action: CandidateAction
    confidence: float
    reasons: list[str] = Field(default_factory=list)
    created_at: datetime
