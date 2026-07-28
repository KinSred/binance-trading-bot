import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.strategy import StrategyCandidate
from app.strategy.candidate_repository import CandidateRepository
from app.strategy.schemas import CandidateAction, StrategyCandidateDTO


@pytest.mark.asyncio
async def test_save_candidate_first_time():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = CandidateRepository(mock_session)
    
    # Mock finding existing candidate (none found)
    mock_result = MagicMock()
    mock_result.scalars().first.return_value = None
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    dto = StrategyCandidateDTO(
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
    
    record, is_new = await repo.save_candidate_if_changed(dto)
    
    assert is_new is True
    assert record.strategy_config_hash == "hash1"
    assert record.supersedes_candidate_id is None
    mock_session.add.assert_called_once()

@pytest.mark.asyncio
async def test_save_candidate_no_change():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = CandidateRepository(mock_session)
    
    existing_record = StrategyCandidate(
        id=uuid.uuid4(),
        strategy_config_hash="hash1"
    )
    
    mock_result = MagicMock()
    mock_result.scalars().first.return_value = existing_record
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    dto = StrategyCandidateDTO(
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
    
    record, is_new = await repo.save_candidate_if_changed(dto)
    
    assert is_new is False
    mock_session.add.assert_not_called()

@pytest.mark.asyncio
async def test_save_candidate_config_change_creates_revision():
    mock_session = AsyncMock(spec=AsyncSession)
    repo = CandidateRepository(mock_session)
    
    old_id = uuid.uuid4()
    older_record = StrategyCandidate(
        id=old_id,
        strategy_config_hash="hash1"
    )
    
    # First execute returns None (no exact match)
    mock_result_exact = MagicMock()
    mock_result_exact.scalars().first.return_value = None
    
    # Second execute returns older record
    mock_result_older = MagicMock()
    mock_result_older.scalars().first.return_value = older_record
    
    mock_session.execute.side_effect = [mock_result_exact, mock_result_older]
    
    dto = StrategyCandidateDTO(
        id=uuid.uuid4(),
        market_snapshot_id=uuid.uuid4(),
        strategy_version="1.0",
        strategy_config_hash="hash2", # Config changed!
        input_hash="input1",
        supersedes_candidate_id=None,
        action=CandidateAction.ENTER_LONG,
        confidence=1.0,
        reasons=[],
        created_at=datetime.now(UTC)
    )
    
    record, is_new = await repo.save_candidate_if_changed(dto)
    
    assert is_new is True
    assert record.strategy_config_hash == "hash2"
    assert record.supersedes_candidate_id == old_id
    mock_session.add.assert_called_once()
