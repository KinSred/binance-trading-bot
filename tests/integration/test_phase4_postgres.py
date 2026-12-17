import uuid
from decimal import Decimal
from unittest.mock import MagicMock

import asyncpg
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import settings
from app.db.base import Base
from app.models.bot import BotState, KillSwitchEvent, KillSwitchState
from app.models.outbox import OutboxEvent
from app.models.trading_workflow import TradeProposal
from app.risk.approval_service import ProposalApprovalService
from app.risk.engine import RiskEngine
from app.risk.services import DailyRiskTracker, KillSwitchService


# DB availability check
async def check_postgres():
    try:
        conn = await asyncpg.connect(settings.async_database_uri.replace("+asyncpg", ""))
        await conn.close()
        return True
    except Exception:
        return False

@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"

@pytest.fixture(autouse=True)
async def check_db_availability(request):
    if "postgres_integration" in request.node.keywords:
        is_available = await check_postgres()
        if not is_available:
            pytest.skip("PostgreSQL database is not available for integration tests")

@pytest.fixture
async def engine_and_session():
    # Setup test DB (we assume it's clean or we clean it)
    engine = create_async_engine(settings.async_database_uri)
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    
    yield engine, session_maker
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()

@pytest.mark.postgres_integration
@pytest.mark.asyncio
async def test_kill_switch_atomic_write(engine_and_session):
    engine, session_maker = engine_and_session
    
    async with session_maker() as session:
        service = KillSwitchService(session)
        
        # Act
        await service.activate_kill_switch("Test reason", "test_op")
        await session.commit()
        
    # Verify
    async with session_maker() as session:
        state = (await session.execute(select(KillSwitchState))).scalar_one_or_none()
        events = (await session.execute(select(KillSwitchEvent))).scalars().all()
        
        assert state is not None
        assert state.active is True
        assert len(events) == 1
        assert events[0].event_type == "ACTIVATED"

@pytest.mark.postgres_integration
@pytest.mark.asyncio
async def test_pause_does_not_trigger_kill_switch(engine_and_session):
    engine, session_maker = engine_and_session
    
    async with session_maker() as session:
        state = BotState(paused=True, pause_reason="Test pause", paused_by="test_op")
        session.add(state)
        await session.commit()
        
    async with session_maker() as session:
        ks_state = (await session.execute(select(KillSwitchState))).scalar_one_or_none()
        # Should be empty or not active
        assert ks_state is None or ks_state.active is False

@pytest.mark.postgres_integration
@pytest.mark.asyncio
async def test_rollover_does_not_reset_kill_switch(engine_and_session):
    engine, session_maker = engine_and_session
    
    async with session_maker() as session:
        # Activate kill switch
        ks_service = KillSwitchService(session)
        await ks_service.activate_kill_switch("Test", "op1")
        await session.commit()
        
    async with session_maker() as session:
        # Trigger rollover (e.g., getting a new daily state)
        daily_service = DailyRiskTracker(session)
        # Pretend it's a new day
        await daily_service.get_or_create_daily_state("acc1", "binance")
        await session.commit()
        
    async with session_maker() as session:
        ks_state = (await session.execute(select(KillSwitchState))).scalar_one_or_none()
        assert ks_state.active is True

@pytest.mark.postgres_integration
@pytest.mark.asyncio
async def test_approval_concurrent_and_supersede(engine_and_session):
    from datetime import UTC, datetime

    from app.models.ai import AIReview
    from app.models.bot import DailyRiskState
    from app.models.market import MarketSnapshot
    from app.models.risk import ExchangeRuleSnapshot, PortfolioSnapshot
    from app.models.strategy import StrategyCandidate
    from app.strategy.schemas import CandidateAction

    engine, session_maker = engine_and_session

    # 1. Create a proposal with valid PostgreSQL foreign keys
    async with session_maker() as session:
        snapshot = MarketSnapshot(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            candle_close_time=datetime.now(UTC),
            indicator_version="1.0.0",
            input_hash="hash_snap",
            source_candle_updated_at=datetime.now(UTC),
            calculation_revision=1,
            close=Decimal("50000.0"),
            volume=Decimal("100.0"),
            warmup_complete=True,
            data_quality_flags=[],
        )
        session.add(snapshot)
        await session.flush()

        candidate = StrategyCandidate(
            market_snapshot_id=snapshot.id,
            strategy_version="1.0.0",
            strategy_config_hash="cfg_hash",
            input_hash="hash_snap",
            action=CandidateAction.ENTER_LONG,
            confidence=1.0,
            reasons=["Test"],
        )
        session.add(candidate)
        await session.flush()

        review = AIReview(
            strategy_candidate_id=candidate.id,
            input_hash="hash_snap",
            prompt_version="1.0",
            schema_version="1.0",
            model="o3-mini",
            model_config_hash="mhash",
            verdict="CONFIRM",
            confidence=0.9,
            reasoning=["OK"],
            market_regime="trend",
            warnings=[],
        )
        session.add(review)

        portfolio = PortfolioSnapshot(
            account_reference="acc_test",
            starting_equity=Decimal("10000"),
            current_equity=Decimal("10000"),
            peak_equity=Decimal("10000"),
        )
        exchange_rules = ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT")
        daily_state = DailyRiskState(
            account_reference="acc_test",
            exchange="binance_testnet",
            trading_day_utc="2026-12-17",
        )
        session.add_all([portfolio, exchange_rules, daily_state])
        await session.flush()

        proposal = TradeProposal(
            id=uuid.uuid4(),
            reviewed_signal_id=review.id,
            strategy_candidate_id=candidate.id,
            status="PENDING_APPROVAL",
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity=Decimal("1.0"),
            entry_price=Decimal("50000.0"),
            idempotency_key="test_prop_1",
        )
        session.add(proposal)
        await session.commit()
        proposal_id = proposal.id
        portfolio_id = portfolio.id
        rules_id = exchange_rules.id
        daily_id = daily_state.id

    # Mock risk engine for approval
    mock_risk_engine = MagicMock(spec=RiskEngine)
    mock_risk_engine.version = "1.1.0"
    mock_risk_engine.config_hash = "abc"
    eval_result = MagicMock()
    eval_result.is_approved = True
    # Let's say terms changed!
    eval_result.adjusted_quantity = Decimal("0.5")  # changed from 1.0
    eval_result.stop_loss_price = Decimal("40000")
    eval_result.take_profit_price = Decimal("60000")
    eval_result.risk_amount = Decimal("500")
    mock_risk_engine.evaluate.return_value = eval_result

    fresh_context = MagicMock()
    fresh_context.market_context.payload = {"close": "50000.0"}
    fresh_context.portfolio.id = portfolio_id
    fresh_context.exchange_rules.id = rules_id
    fresh_context.market_context.context_hash = "hash1"
    fresh_context.daily_state.id = daily_id
    
    async with session_maker() as session:
        service = ProposalApprovalService(session, mock_risk_engine)
        
        try:
            await service.approve_proposal(proposal_id, "op1", fresh_context)
            await session.commit()
        except ValueError as e:
            assert "Superseded by new proposal" in str(e)
            await session.commit()
            
    async with session_maker() as session:
        old_prop = (await session.execute(select(TradeProposal).where(TradeProposal.id == proposal_id))).scalar_one()
        assert old_prop.status == "SUPERSEDED"
        
        new_prop = (await session.execute(select(TradeProposal).where(TradeProposal.supersedes_proposal_id == proposal_id))).scalar_one()
        assert new_prop.status == "PENDING_APPROVAL"
        assert new_prop.quantity == Decimal("0.5")

@pytest.mark.postgres_integration
@pytest.mark.asyncio
async def test_rollback_does_not_leave_orphan_outbox(engine_and_session):
    engine, session_maker = engine_and_session
    
    async with session_maker() as session:
        # Create an outbox event, but then rollback
        outbox = OutboxEvent(
            aggregate_type="Test",
            aggregate_id="123",
            event_type="Test",
            payload={"test": True},
            idempotency_key="123",
        )
        session.add(outbox)
        await session.flush()
        
        await session.rollback()
        
    async with session_maker() as session:
        events = (await session.execute(select(OutboxEvent))).scalars().all()
        assert len(events) == 0
