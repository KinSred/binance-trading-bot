import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.review_repository import AIReviewRepository
from app.ai.schemas import AIReviewerOutput, AIReviewVerdict
from app.models.ai import AIReview
from app.strategy.schemas import CandidateAction, StrategyCandidateDTO


@pytest.mark.asyncio
async def test_save_review_first_time():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = AIReviewRepository(mock_session)
    
    # Mock finding existing review (none found)
    mock_result = MagicMock()
    mock_result.scalars().first.return_value = None
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    candidate = StrategyCandidateDTO(
        id=uuid.uuid4(),
        market_snapshot_id=uuid.uuid4(),
        strategy_version="1.0",
        strategy_config_hash="hash1",
        input_hash="input1",
        supersedes_candidate_id=None,
        action=CandidateAction.ENTER_LONG,
        confidence=1.0,
        reasons=[],
        created_at=datetime.now(UTC)
    )
    
    output = AIReviewerOutput(
        verdict=AIReviewVerdict.CONFIRM,
        confidence=0.9,
        reasoning=["Looking good"],
        market_regime="trending",
        warnings=[]
    )
    
    record, is_new = await repo.save_review_if_changed(
        candidate=candidate,
        output=output,
        prompt_version="1.0",
        schema_version="1.0",
        model="o3-mini",
        model_config_hash="hash"
    )
    
    assert is_new is True
    assert record.verdict == "CONFIRM"
    mock_session.add.assert_called_once()

@pytest.mark.asyncio
async def test_save_review_no_change():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = AIReviewRepository(mock_session)
    
    existing = AIReview(
        id=uuid.uuid4(),
        verdict="CONFIRM"
    )
    
    mock_result = MagicMock()
    mock_result.scalars().first.return_value = existing
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    candidate = StrategyCandidateDTO(
        id=uuid.uuid4(),
        market_snapshot_id=uuid.uuid4(),
        strategy_version="1.0",
        strategy_config_hash="hash1",
        input_hash="input1",
        supersedes_candidate_id=None,
        action=CandidateAction.ENTER_LONG,
        confidence=1.0,
        reasons=[],
        created_at=datetime.now(UTC)
    )
    
    output = AIReviewerOutput(
        verdict=AIReviewVerdict.CONFIRM,
        confidence=0.9,
        reasoning=["Looking good"],
        market_regime="trending",
        warnings=[]
    )
    
    record, is_new = await repo.save_review_if_changed(
        candidate=candidate,
        output=output,
        prompt_version="1.0",
        schema_version="1.0",
        model="o3-mini",
        model_config_hash="hash"
    )
    
    assert is_new is False
    assert record == existing
    mock_session.add.assert_not_called()
