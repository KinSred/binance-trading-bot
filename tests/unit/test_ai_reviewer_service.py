import uuid
from datetime import UTC, datetime

import pytest

from app.ai.client import FakeAIReviewerClient
from app.ai.reviewer_service import ReviewerService
from app.ai.schemas import AIReviewerOutput
from app.strategy.schemas import (
    AIReviewVerdict,
    CandidateAction,
    ReviewOutcome,
    StrategyCandidateDTO,
)


def _make_candidate(action: CandidateAction) -> StrategyCandidateDTO:
    return StrategyCandidateDTO(
        id=uuid.uuid4(),
        market_snapshot_id=uuid.uuid4(),
        strategy_version="1.0",
        strategy_config_hash="hash",
        input_hash="hash",
        supersedes_candidate_id=None,
        action=action,
        confidence=1.0,
        reasons=[],
        created_at=datetime.now(UTC)
    )

@pytest.mark.asyncio
async def test_bypass_hold():
    client = FakeAIReviewerClient()
    service = ReviewerService(client)
    
    candidate = _make_candidate(CandidateAction.HOLD)
    outcome, output = await service.review(candidate)
    
    assert outcome == ReviewOutcome.BYPASSED
    assert output is None

@pytest.mark.asyncio
async def test_bypass_exit():
    client = FakeAIReviewerClient()
    service = ReviewerService(client)
    
    candidate = _make_candidate(CandidateAction.EXIT)
    outcome, output = await service.review(candidate)
    
    assert outcome == ReviewOutcome.BYPASSED
    assert output is None

@pytest.mark.asyncio
async def test_confirm_high_confidence():
    override = AIReviewerOutput(
        verdict=AIReviewVerdict.CONFIRM,
        confidence=0.9,
        reasoning=[],
        market_regime="trending",
        warnings=[]
    )
    client = FakeAIReviewerClient(override_output=override)
    service = ReviewerService(client, confidence_threshold=0.8)
    
    candidate = _make_candidate(CandidateAction.ENTER_LONG)
    outcome, output = await service.review(candidate)
    
    assert outcome == ReviewOutcome.PASSED
    assert output is not None
    assert output.verdict == AIReviewVerdict.CONFIRM

@pytest.mark.asyncio
async def test_confirm_low_confidence():
    override = AIReviewerOutput(
        verdict=AIReviewVerdict.CONFIRM,
        confidence=0.7, # Below 0.8
        reasoning=[],
        market_regime="trending",
        warnings=[]
    )
    client = FakeAIReviewerClient(override_output=override)
    service = ReviewerService(client, confidence_threshold=0.8)
    
    candidate = _make_candidate(CandidateAction.ENTER_LONG)
    outcome, output = await service.review(candidate)
    
    assert outcome == ReviewOutcome.FAILED_CLOSED
    assert output is not None
    assert output.verdict == AIReviewVerdict.CONFIRM

@pytest.mark.asyncio
async def test_veto_blocked():
    override = AIReviewerOutput(
        verdict=AIReviewVerdict.VETO,
        confidence=0.99,
        reasoning=[],
        market_regime="ranging",
        warnings=[]
    )
    client = FakeAIReviewerClient(override_output=override)
    service = ReviewerService(client, confidence_threshold=0.8)
    
    candidate = _make_candidate(CandidateAction.ENTER_LONG)
    outcome, output = await service.review(candidate)
    
    assert outcome == ReviewOutcome.BLOCKED
    assert output is not None
    assert output.verdict == AIReviewVerdict.VETO

@pytest.mark.asyncio
async def test_fail_closed_exception():
    client = FakeAIReviewerClient(fail=True)
    service = ReviewerService(client)
    
    candidate = _make_candidate(CandidateAction.ENTER_LONG)
    outcome, output = await service.review(candidate)
    
    assert outcome == ReviewOutcome.BLOCKED
    assert output is not None
    assert output.verdict == AIReviewVerdict.ABSTAIN
    assert "System error" in output.reasoning[0]
