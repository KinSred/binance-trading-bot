"""OpenAI structured-output Trade Reviewer client with fail-closed semantics."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Protocol

from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncOpenAI,
    InternalServerError,
    RateLimitError,
)

from app.ai.schemas import AIReviewerOutput
from app.strategy.schemas import AIReviewVerdict, StrategyCandidateDTO

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTIONS = (
    "You are an independent quantitative trading risk reviewer for a spot-only Binance trading bot. "
    "Evaluate whether the deterministic strategy entry candidate is structurally sound or should be vetoed. "
    "You have no exchange credentials and cannot override deterministic risk rules. "
    "When uncertain or when market structure looks extended or choppy, prefer VETO or ABSTAIN."
)


class AIReviewerClient(Protocol):
    async def review_candidate(
        self,
        candidate: StrategyCandidateDTO,
        indicator_context: dict[str, Any] | None = None,
    ) -> AIReviewerOutput | None: ...


class OpenAIReviewerClient:
    """OpenAI Responses API structured-output reviewer client (`openai>=1.68`)."""

    def __init__(self, api_key: str, model: str = "o3-mini") -> None:
        self.client = AsyncOpenAI(
            api_key=api_key,
            max_retries=0,
            timeout=30.0,
        )
        self.model = model

    async def review_candidate(
        self,
        candidate: StrategyCandidateDTO,
        indicator_context: dict[str, Any] | None = None,
    ) -> AIReviewerOutput | None:
        prompt = self._build_prompt(candidate, indicator_context=indicator_context)

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                response = await self.client.responses.parse(
                    model=self.model,
                    instructions=SYSTEM_INSTRUCTIONS,
                    input=prompt,
                    text_format=AIReviewerOutput,
                    store=False,
                )
                parsed = response.output_parsed
                if parsed is None:
                    return None
                if isinstance(parsed, AIReviewerOutput):
                    return parsed
                return AIReviewerOutput.model_validate(parsed, from_attributes=True)
            except (APITimeoutError, APIConnectionError, InternalServerError, RateLimitError) as exc:
                logger.warning(
                    "OpenAI transient error on attempt %d/%d: %s",
                    attempt,
                    max_attempts,
                    exc,
                )
                if attempt == max_attempts:
                    raise
                await asyncio.sleep(2 ** (attempt - 1))
            except Exception as exc:
                logger.error("OpenAI terminal error: %s", exc)
                raise

        return None

    def _build_prompt(
        self,
        candidate: StrategyCandidateDTO,
        indicator_context: dict[str, Any] | None = None,
    ) -> str:
        data: dict[str, Any] = {
            "candidate_id": str(candidate.id),
            "action": candidate.action.value,
            "strategy_version": candidate.strategy_version,
            "confidence": candidate.confidence,
            "reasons": candidate.reasons,
        }
        if indicator_context:
            clean_ctx = {
                k: str(v) if v is not None else None
                for k, v in indicator_context.items()
                if k in {"symbol", "timeframe", "close", "ema20", "ema50", "rsi14", "atr14", "volume", "volume_sma20"}
            }
            if clean_ctx:
                data["indicators"] = clean_ctx
        return f"Review this spot entry candidate:\n{json.dumps(data, indent=2)}"


class FailClosedNoKeyReviewerClient:
    """
    Production fail-closed reviewer used when `OPENAI_API_KEY` is absent or placeholder.

    Always returns `ABSTAIN` with `0.0` confidence so the ReviewerService fails closed
    to HOLD and never auto-confirms entries without an actual AI review.
    """

    model = "fail-closed-no-key"

    async def review_candidate(
        self,
        candidate: StrategyCandidateDTO,
        indicator_context: dict[str, Any] | None = None,
    ) -> AIReviewerOutput | None:
        _ = (candidate, indicator_context)
        return AIReviewerOutput(
            verdict=AIReviewVerdict.ABSTAIN,
            confidence=0.0,
            reasoning=["OPENAI_API_KEY is not configured; fail-closed to HOLD."],
            market_regime="unknown",
            warnings=["Fail-closed: AI reviewer credentials not configured"],
        )


class FakeAIReviewerClient:
    """Deterministic test double for unit and integration tests."""

    def __init__(self, override_output: AIReviewerOutput | None = None, fail: bool = False) -> None:
        self.override_output = override_output
        self.fail = fail

    async def review_candidate(
        self,
        candidate: StrategyCandidateDTO,
        indicator_context: dict[str, Any] | None = None,
    ) -> AIReviewerOutput | None:
        _ = (candidate, indicator_context)
        if self.fail:
            raise Exception("Simulated FakeAIReviewerClient failure")

        if self.override_output:
            return self.override_output

        return AIReviewerOutput(
            verdict=AIReviewVerdict.CONFIRM,
            confidence=0.9,
            reasoning=["Looks good", "Trend is up"],
            market_regime="trending_up",
            warnings=[],
        )
