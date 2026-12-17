from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.execution.service import ExecutionIntentApplicationService


@pytest.mark.asyncio
async def test_create_intent_success():
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    
    mock_result = MagicMock()
    # 4 DB calls: bot, ks, proposal, approval, existing
    mock_result.scalar_one_or_none.side_effect = [
        MagicMock(paused=False), # bot_state
        MagicMock(active=False), # ks_state
        MagicMock(id="p1", status="APPROVED"), # proposal
        MagicMock(id="a1", decision="APPROVED"), # approval
        None # existing intent
    ]
    mock_session.execute.return_value = mock_result
    
    service = ExecutionIntentApplicationService(mock_session)
    
    with patch("app.execution.service.PreflightValidator") as mock_validator:
        instance = mock_validator.return_value
        instance.validate.return_value = {
            "is_valid": True,
            "intent_hash": "testhash"
        }
        
        intent = await service.create_and_validate_intent("p1", "c1", None)
        
        assert intent.status == "READY_FOR_TEST_ORDER"
        assert intent.intent_hash == "testhash"
        mock_session.add.assert_called_once_with(intent)
        mock_session.flush.assert_called_once()

@pytest.mark.asyncio
async def test_create_intent_preflight_failure():
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.side_effect = [
        MagicMock(), MagicMock(), MagicMock(), MagicMock(), None
    ]
    mock_session.execute.return_value = mock_result
    
    service = ExecutionIntentApplicationService(mock_session)
    
    with patch("app.execution.service.PreflightValidator") as mock_validator:
        instance = mock_validator.return_value
        instance.validate.return_value = {
            "is_valid": False,
            "reason_code": "BOT_PAUSED",
            "warnings": []
        }
        
        intent = await service.create_and_validate_intent("p1", "c1", None)
        
        assert intent.status == "PRECHECK_FAILED"
        assert intent.last_error == "BOT_PAUSED"
        assert mock_session.add.call_count == 2 # Added AuditEvent + Intent
        mock_session.flush.assert_called_once()
