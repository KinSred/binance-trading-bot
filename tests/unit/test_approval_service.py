import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas import AIReviewerOutput, AIReviewVerdict
from app.models.bot import BotState, DailyRiskState
from app.models.risk import (
    ExchangeRuleSnapshot,
    MarketExecutionContext,
    PortfolioSnapshot,
)
from app.models.trading_workflow import TradeProposal
from app.risk.approval_service import ProposalApprovalService
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext, RiskEvaluationResult
from app.strategy.schemas import CandidateAction, StrategyCandidateDTO


def _dummy_context():
    return ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.3333"}, context_hash="h")
    )

@pytest.mark.asyncio
async def test_approve_proposal_not_found():
    mock_session = AsyncMock(spec=AsyncSession)
    engine = RiskEngine()
    service = ProposalApprovalService(mock_session, engine)
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_session.execute.return_value = mock_result
    
    with pytest.raises(ValueError, match="Proposal not found"):
        await service.approve_proposal(uuid.uuid4(), "op-1", _dummy_context())

@pytest.mark.asyncio
async def test_approve_proposal_already_approved():
    mock_session = AsyncMock(spec=AsyncSession)
    engine = RiskEngine()
    service = ProposalApprovalService(mock_session, engine)
    
    proposal = TradeProposal(id=uuid.uuid4(), status="APPROVED", symbol="BTCUSDT", side="BUY", order_type="MARKET", quantity=Decimal("1.0"), entry_price=Decimal("100.0"), idempotency_key="key1")
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = proposal
    mock_session.execute.return_value = mock_result
    
    with pytest.raises(ValueError, match="Proposal is in terminal state: APPROVED"):
        await service.approve_proposal(proposal.id, "op-1", _dummy_context())

@pytest.mark.asyncio
async def test_reject_proposal():
    mock_session = AsyncMock(spec=AsyncSession)
    engine = RiskEngine()
    service = ProposalApprovalService(mock_session, engine)
    
    proposal = TradeProposal(id=uuid.uuid4(), status="PENDING_APPROVAL", symbol="BTCUSDT", side="BUY", order_type="MARKET", quantity=Decimal("1.0"), entry_price=Decimal("100.0"), idempotency_key="key2")
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = proposal
    mock_session.execute.return_value = mock_result
    
    approval = await service.reject_proposal(proposal.id, "op-1", "Don't like it")
    
    assert proposal.status == "REJECTED"
    assert approval.decision == "REJECTED"
    assert approval.reason == "Don't like it"
    mock_session.add.assert_any_call(approval)

@pytest.mark.asyncio
async def test_approve_proposal_superseded():
    mock_session = AsyncMock(spec=AsyncSession)
    mock_engine = MagicMock(spec=RiskEngine)
    mock_engine.version = "1.1.0"
    mock_engine.config_hash = "hash"
    service = ProposalApprovalService(mock_session, mock_engine)
    
    proposal = TradeProposal(
        id=uuid.uuid4(), 
        status="PENDING_APPROVAL",
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        entry_price=Decimal("100.0"),
        quantity=Decimal("1.0"),
        stop_loss_price=Decimal("95.0"),
        take_profit_price=Decimal("105.0"),
        risk_amount=Decimal("5.0"),
        risk_decision_id=uuid.uuid4(),
        idempotency_key="key3"
    )
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = proposal
    mock_session.execute.return_value = mock_result
    
    # Engine returns different terms
    mock_engine.evaluate.return_value = RiskEvaluationResult(
        is_approved=True,
        adjusted_quantity=Decimal("2.0"),
        stop_loss_price=Decimal("94.0"),
        take_profit_price=Decimal("106.0"),
        risk_amount=Decimal("10.0")
    )
    
    service._fetch_fresh_context = AsyncMock() # type: ignore
    
    with pytest.raises(ValueError, match="Proposal terms changed"):
        await service.approve_proposal(proposal.id, "op-1", _dummy_context())
        
    assert proposal.status == "SUPERSEDED"

@pytest.mark.asyncio
async def test_approve_proposal_success():
    mock_session = AsyncMock(spec=AsyncSession)
    mock_engine = MagicMock(spec=RiskEngine)
    mock_engine.version = "1.1.0"
    mock_engine.config_hash = "hash"
    service = ProposalApprovalService(mock_session, mock_engine)
    
    proposal = TradeProposal(
        id=uuid.uuid4(), 
        status="PENDING_APPROVAL",
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        entry_price=Decimal("100.0"),
        quantity=Decimal("1.0"),
        stop_loss_price=Decimal("95.0"),
        take_profit_price=Decimal("105.0"),
        risk_amount=Decimal("5.0"),
        risk_decision_id=uuid.uuid4(),
        idempotency_key="key4"
    )
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = proposal
    mock_session.execute.return_value = mock_result
    
    # Engine returns exactly matching terms
    mock_engine.evaluate.return_value = RiskEvaluationResult(
        is_approved=True,
        adjusted_quantity=Decimal("1.0"),
        stop_loss_price=Decimal("95.0"),
        take_profit_price=Decimal("105.0"),
        risk_amount=Decimal("5.0")
    )
    
    service._fetch_fresh_context = AsyncMock() # type: ignore
    
    approval = await service.approve_proposal(proposal.id, "op-1", _dummy_context())
    
    assert proposal.status == "APPROVED"
    assert approval.decision == "APPROVED"

@pytest.mark.asyncio
async def test_approve_proposal_ineligible():
    mock_session = AsyncMock(spec=AsyncSession)
    mock_engine = MagicMock(spec=RiskEngine)
    service = ProposalApprovalService(mock_session, mock_engine)
    
    proposal = TradeProposal(
        id=uuid.uuid4(), 
        status="PENDING_APPROVAL",
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        entry_price=Decimal("100.0"),
        quantity=Decimal("1.0"),
        stop_loss_price=Decimal("95.0"),
        take_profit_price=Decimal("105.0"),
        risk_amount=Decimal("5.0"),
        risk_decision_id=uuid.uuid4(),
        idempotency_key="key5"
    )
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = proposal
    mock_session.execute.return_value = mock_result
    
    # Engine returns false
    mock_engine.evaluate.return_value = RiskEvaluationResult(
        is_approved=False,
        rejection_reason="Drawdown"
    )
    
    service._fetch_fresh_context = AsyncMock() # type: ignore
    
    with pytest.raises(ValueError, match="Approval failed risk re-validation: Drawdown"):
        await service.approve_proposal(proposal.id, "op-1", _dummy_context())
        
    assert proposal.status == "REJECTED"
