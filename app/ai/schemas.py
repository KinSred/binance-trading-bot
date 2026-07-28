from pydantic import BaseModel, Field

from app.strategy.schemas import AIReviewVerdict


class AIReviewerOutput(BaseModel):
    """Structured output expected from the OpenAI Reviewer."""
    verdict: AIReviewVerdict
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence in the verdict from 0.0 to 1.0")
    reasoning: list[str] = Field(..., description="Step-by-step reasoning for the verdict")
    market_regime: str = Field(..., description="Perceived market regime (e.g. trending, ranging, volatile)")
    warnings: list[str] = Field(default_factory=list, description="Any warnings or risks identified")
