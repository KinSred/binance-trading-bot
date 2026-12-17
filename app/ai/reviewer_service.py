"""AI Trade Reviewer application service enforcing invocation policy and fail-closed semantics."""

from __future__ import annotations

import inspect
import logging
from typing import Any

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
    def __init__(self, client: AIReviewerClient, confidence_threshold: float = 0.8) -> None:
        self.client = client
        self.confidence_threshold = confidence_threshold

    async def review(
        self,
        candidate: StrategyCandidateDTO,
        indicator_context: dict[str, Any] | None = None,
    ) -> tuple[ReviewOutcome, AIReviewerOutput | None]:
        """
        Applies AI Invocation Policy and Confidence Semantics.
        Returns the final ReviewOutcome and the AIReviewerOutput if one was generated.
        """
        # 1. Invocation Policy
        if candidate.action == CandidateAction.HOLD:
            return ReviewOutcome.BYPASSED, None

        if candidate.action == CandidateAction.EXIT:
            return ReviewOutcome.BYPASSED, None

        if candidate.action != CandidateAction.ENTER_LONG:
            return ReviewOutcome.BLOCKED, None

        # 2. Invoke AI with Fallback Policy (Fail-Closed)
        output: AIReviewerOutput | None = None
        last_error: Exception | None = None
        try:
            sig = inspect.signature(self.client.review_candidate)
            if indicator_context is not None and (
                "indicator_context" in sig.parameters
                or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
            ):
                output = await self.client.review_candidate(candidate, indicator_context=indicator_context)
            else:
                output = await self.client.review_candidate(candidate)
        except Exception as exc:
            last_error = exc
            logger.warning("AI Reviewer failed: %s", exc)

        if output is None:
            logger.error("AI Reviewer exhausted retries, falling back to ABSTAIN: %s", last_error)
            output = AIReviewerOutput(
                verdict=AIReviewVerdict.ABSTAIN,
                confidence=0.0,
                reasoning=[f"System error: {str(last_error)}"],
                market_regime="unknown",
                warnings=["Fail-closed due to exception"],
            )

        # 3. Confidence Semantics
        if output.verdict == AIReviewVerdict.CONFIRM:
            if output.confidence >= self.confidence_threshold:
                return ReviewOutcome.PASSED, output
            return ReviewOutcome.FAILED_CLOSED, output

        # VETO or ABSTAIN
        return ReviewOutcome.BLOCKED, output
