import asyncio
import json
import logging
from typing import Protocol, cast

from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncOpenAI,
    InternalServerError,
    RateLimitError,
)

from app.ai.schemas import AIReviewerOutput
from app.strategy.schemas import StrategyCandidateDTO

logger = logging.getLogger(__name__)


class AIReviewerClient(Protocol):
    async def review_candidate(self, candidate: StrategyCandidateDTO) -> AIReviewerOutput | None:
        ...

class OpenAIReviewerClient:
    def __init__(self, api_key: str, model: str = "o3-mini"):
        self.client = AsyncOpenAI(
            api_key=api_key,
            max_retries=0,
            timeout=30.0
        )
        self.model = model

    async def review_candidate(self, candidate: StrategyCandidateDTO) -> AIReviewerOutput | None:
        prompt = self._build_prompt(candidate)
        
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                response = await self.client.responses.parse(  # type: ignore[attr-defined]
                    model=self.model,
                    messages=[
                        {"role": "developer", "content": "You are a quantitative trading assistant."},
                        {"role": "user", "content": prompt}
                    ],
                    text_format=AIReviewerOutput,
                    store=False
                )
                return cast(AIReviewerOutput | None, response.output_parsed)
            except (APITimeoutError, APIConnectionError, InternalServerError, RateLimitError) as e:
                logger.warning(f"OpenAI transient error on attempt {attempt}/{max_attempts}: {e}")
                if attempt == max_attempts:
                    raise
                await asyncio.sleep(2 ** (attempt - 1))
            except Exception as e:
                logger.error(f"OpenAI terminal error: {e}")
                raise
                
        return None
        
    def _build_prompt(self, candidate: StrategyCandidateDTO) -> str:
        data = {
            "candidate_id": str(candidate.id),
            "action": candidate.action.value,
            "reasons": candidate.reasons
        }
        return f"Review this entry candidate:\n{json.dumps(data, indent=2)}"

class FakeAIReviewerClient:
    def __init__(self, override_output: AIReviewerOutput | None = None, fail: bool = False):
        self.override_output = override_output
        self.fail = fail

    async def review_candidate(self, candidate: StrategyCandidateDTO) -> AIReviewerOutput | None:
        if self.fail:
            raise Exception("Simulated FakeAIReviewerClient failure")
            
        if self.override_output:
            return self.override_output
            
        from app.strategy.schemas import AIReviewVerdict
        return AIReviewerOutput(
            verdict=AIReviewVerdict.CONFIRM,
            confidence=0.9,
            reasoning=["Looks good", "Trend is up"],
            market_regime="trending_up",
            warnings=[]
        )
