import logging

from app.ai.client import AIReviewerClient
from app.ai.schemas import AIReviewerOutput
from app.strategy.schemas import (
    AIReviewVerdict,
    CandidateAction,
    ReviewOutcome,
    StrategyCandidateDTO,
)

logger = logging.getLogger(__name__)

class ReviewerService:
    def __init__(self, client: AIReviewerClient, confidence_threshold: float = 0.8):
        self.client = client
        self.confidence_threshold = confidence_threshold

    async def review(self, candidate: StrategyCandidateDTO) -> tuple[ReviewOutcome, AIReviewerOutput | None]:
        """
        Applies AI Invocation Policy and Confidence Semantics.
        Returns the final ReviewOutcome and the AIReviewerOutput if one was generated.
        """
        # 1. Invocation Policy
        if candidate.action == CandidateAction.HOLD:
            # HOLD is persisted but not reviewed. It stops here.
            return ReviewOutcome.BYPASSED, None
            
        if candidate.action == CandidateAction.EXIT:
            # Protective EXIT bypasses AI. Outcome is BYPASSED.
            return ReviewOutcome.BYPASSED, None
            
        # AI is only called for ENTER_LONG
        if candidate.action != CandidateAction.ENTER_LONG:
            # Should not happen given current enums, but safe fallback
            return ReviewOutcome.BLOCKED, None
            
        # 2. Invoke AI with Fallback Policy (Fail-Closed)
        output = None
        last_error = None
        try:
            output = await self.client.review_candidate(candidate)
        except Exception as e:
            last_error = e
            logger.warning(f"AI Reviewer failed: {e}")
                
        if output is None:
            logger.error(f"AI Reviewer exhausted retries, falling back to ABSTAIN: {last_error}")
            output = AIReviewerOutput(
                verdict=AIReviewVerdict.ABSTAIN,
                confidence=0.0,
                reasoning=[f"System error: {str(last_error)}"],
                market_regime="unknown",
                warnings=["Fail-closed due to exception"]
            )
            
        # 3. Confidence Semantics
        if output.verdict == AIReviewVerdict.CONFIRM:
            if output.confidence >= self.confidence_threshold:
                return ReviewOutcome.PASSED, output
            else:
                return ReviewOutcome.FAILED_CLOSED, output
                
        # VETO or ABSTAIN
        return ReviewOutcome.BLOCKED, output
