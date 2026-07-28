import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas import AIReviewerOutput
from app.models.ai import AIReview
from app.strategy.schemas import StrategyCandidateDTO


class AIReviewRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
        
    async def save_review_if_changed(
        self, 
        candidate: StrategyCandidateDTO, 
        output: AIReviewerOutput, 
        prompt_version: str,
        schema_version: str,
        model: str,
        model_config_hash: str
    ) -> tuple[AIReview | None, bool]:
        """
        Saves the AI review. Checks for idempotency based on input_hash, prompt, schema, and model configs.
        Returns (AIReview, is_new).
        """
        stmt = select(AIReview).where(
            AIReview.strategy_candidate_id == candidate.id,
            AIReview.input_hash == candidate.input_hash,
            AIReview.prompt_version == prompt_version,
            AIReview.schema_version == schema_version,
            AIReview.model == model,
            AIReview.model_config_hash == model_config_hash
        )
        result = await self.session.execute(stmt)
        existing = result.scalars().first()
        
        if existing:
            return existing, False
            
        record = AIReview(
            id=uuid.uuid4(),
            strategy_candidate_id=candidate.id,
            input_hash=candidate.input_hash,
            prompt_version=prompt_version,
            schema_version=schema_version,
            model=model,
            model_config_hash=model_config_hash,
            verdict=output.verdict.value,
            confidence=output.confidence,
            reasoning=output.reasoning,
            market_regime=output.market_regime,
            warnings=output.warnings
        )
        self.session.add(record)
        return record, True
