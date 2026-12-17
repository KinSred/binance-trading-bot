import asyncio
import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.future import select

from app.ai.schemas import AIReviewerOutput, AIReviewVerdict
from app.db.base import Base
from app.models.ai import AIReview
from app.models.bot import BotState, DailyRiskState
from app.models.market import MarketSnapshot
from app.models.outbox import OutboxEvent
from app.models.risk import ExchangeRuleSnapshot, PortfolioSnapshot
from app.models.strategy import StrategyCandidate
from app.models.trading_workflow import ProposalApproval, TradeProposal
from app.risk.approval_service import ProposalApprovalService
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext, RiskEvaluationResult
from app.strategy.schemas import CandidateAction, StrategyCandidateDTO

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


class MockEngine(RiskEngine):
    def evaluate(self, context: ReviewedSignalContext) -> RiskEvaluationResult:
        return RiskEvaluationResult(
            is_approved=True,
            adjusted_quantity=Decimal("5.0"),
            stop_loss_price=Decimal("98.0000"),
            take_profit_price=Decimal("104.0000"),
            risk_amount=Decimal("10.0000")
        )

@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")
async def test_concurrent_approval():
    engine = create_async_engine(DATABASE_URL)
    
    # Create tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        
    async_session = async_sessionmaker(engine, expire_on_commit=False)
    
    async with async_session() as db_session:
        # Setup mock data with valid PostgreSQL foreign-key chain
        portfolio = PortfolioSnapshot(
            account_reference="test",
            starting_equity=Decimal("1000"),
            current_equity=Decimal("1000"),
            peak_equity=Decimal("1000"),
        )
        db_session.add(portfolio)
        exchange_rules = ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT")
        db_session.add(exchange_rules)
        daily_state = DailyRiskState(
            account_reference="test",
            exchange="binance_testnet",
            trading_day_utc="2026-07-22",
        )
        db_session.add(daily_state)

        snapshot = MarketSnapshot(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            candle_close_time=datetime.now(UTC),
            indicator_version="1.0.0",
            input_hash="h",
            source_candle_updated_at=datetime.now(UTC),
            calculation_revision=1,
            close=Decimal("100.0"),
            volume=Decimal("1000.0"),
            warmup_complete=True,
            data_quality_flags=[],
        )
        db_session.add(snapshot)
        await db_session.flush()

        candidate = StrategyCandidate(
            market_snapshot_id=snapshot.id,
            action=CandidateAction.ENTER_LONG,
            strategy_version="1",
            strategy_config_hash="h",
            input_hash="h",
            confidence=0.9,
        )
        db_session.add(candidate)
        await db_session.flush()

        review = AIReview(
            strategy_candidate_id=candidate.id,
            verdict="CONFIRM",
            confidence=0.9,
            market_regime="trend",
            input_hash="h",
            prompt_version="1",
            schema_version="1",
            model="gpt",
            model_config_hash="h",
        )
        db_session.add(review)
        await db_session.flush()

        proposal = TradeProposal(
            reviewed_signal_id=review.id,
            strategy_candidate_id=candidate.id,
            status="PENDING_APPROVAL",
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity=Decimal("5.0"),
            entry_price=Decimal("100.0"),
            stop_loss_price=Decimal("98.0000"),
            take_profit_price=Decimal("104.0000"),
            risk_amount=Decimal("10.0000"),
            idempotency_key=f"prop_{uuid.uuid4()}",
        )
        db_session.add(proposal)
        await db_session.commit()

        proposal_id = proposal.id
        candidate_id = candidate.id
        snapshot_id = snapshot.id

    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=candidate_id,
            market_snapshot_id=snapshot_id,
            action=CandidateAction.ENTER_LONG,
            reasons=[],
            strategy_version="1",
            strategy_config_hash="h",
            input_hash="h",
            supersedes_candidate_id=None,
            confidence=0.9,
            created_at=datetime.now(UTC),
        ),
        ai_output=AIReviewerOutput(
            verdict=AIReviewVerdict.CONFIRM,
            confidence=0.9,
            reasoning=[],
            market_regime="trend",
            warnings=[]
        ),
        portfolio=portfolio,
        exchange_rules=exchange_rules,
        daily_state=daily_state,
        bot_state=BotState(paused=False),
        market_context=None # type: ignore
    )
    # mock payload
    class MockMarketContext:
        payload = {"close": "100.0"}
        context_hash = "h"
    context.market_context = MockMarketContext() # type: ignore

    async def approve_task(operator_id: str):
        async with async_session() as session:
            service = ProposalApprovalService(session, MockEngine())
            try:
                await service.approve_proposal(proposal_id, operator_id, context)
                await session.commit()
                return "SUCCESS"
            except ValueError as e:
                await session.rollback()
                return str(e)
            except Exception as e:
                await session.rollback()
                return str(e)

    results = await asyncio.gather(
        approve_task("operator_1"),
        approve_task("operator_2")
    )

    successes = [r for r in results if r == "SUCCESS"]
    failures = [r for r in results if r != "SUCCESS"]
    
    assert len(successes) == 1
    assert len(failures) == 1
    assert "terminal state" in failures[0]

    async with async_session() as session:
        stmt = select(TradeProposal).where(TradeProposal.id == proposal_id)
        p = (await session.execute(stmt)).scalar_one()
        assert p.status == "APPROVED"
        
        stmt_appr = select(ProposalApproval).where(ProposalApproval.proposal_id == proposal_id)
        approvals = (await session.execute(stmt_appr)).scalars().all()
        assert len(approvals) == 1
        
        stmt_outbox = select(OutboxEvent).where(OutboxEvent.aggregate_id == str(proposal_id))
        outboxes = (await session.execute(stmt_outbox)).scalars().all()
        assert len(outboxes) == 1
