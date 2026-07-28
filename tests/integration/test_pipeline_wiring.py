from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai.client import FakeAIReviewerClient
from app.ai.review_repository import AIReviewRepository
from app.ai.reviewer_service import ReviewerService
from app.db.base import Base
from app.indicators.engine import IndicatorEngine
from app.market_data.snapshot_repository import SnapshotRepository
from app.models.market import Candle
from app.strategy.candidate_repository import CandidateRepository
from app.strategy.engine import StrategyEngine
from app.strategy.schemas import PositionContext


@pytest.mark.asyncio
async def test_pipeline_wiring():
    # Setup in-memory SQLite for testing the pipeline
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    async_session = async_sessionmaker(engine, expire_on_commit=False)
    
    # 1. Create fake candles to ensure warmup is complete
    candles = []
    base_time = datetime(2023, 1, 1, 0, 0, tzinfo=UTC)
    # 60 candles to warm up EMA50
    for i in range(60):
        c = Candle(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            open_time=base_time,
            close_time=base_time, # Simplify for test
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("90"),
            close=Decimal("105") if i > 50 else Decimal("95"), # Up trend at the end
            volume=Decimal("1000"),
            is_closed=True
        )
        candles.append(c)
        
    # 2. Indicators
    indicator_engine = IndicatorEngine()
    snapshot_dto = indicator_engine.calculate(candles, "15m")
    assert snapshot_dto is not None
    assert snapshot_dto.warmup_complete is True
    
    # 3. Snapshot Repo
    async with async_session() as session:
        snapshot_repo = SnapshotRepository(session)
        saved_snapshot, is_new_rev = await snapshot_repo.save_snapshot_if_changed(snapshot_dto)
        await session.commit()
        
    assert is_new_rev is True
    assert saved_snapshot is not None
    
    # 4. Strategy Engine
    strategy_engine = StrategyEngine()
    position = PositionContext(is_open=False)
    candidate_dto = strategy_engine.evaluate(
        snapshot=saved_snapshot,
        position=position,
        evaluation_time=datetime.now(UTC)
    )
    
    # 5. Candidate Repo
    async with async_session() as session:
        candidate_repo = CandidateRepository(session)
        saved_candidate, is_new_cand = await candidate_repo.save_candidate_if_changed(candidate_dto)
        await session.commit()
        
    assert is_new_cand is True
    
    # 6. AI Review
    if candidate_dto.action == "ENTER_LONG":
        ai_client = FakeAIReviewerClient()
        reviewer = ReviewerService(ai_client)
        
        outcome, ai_output = await reviewer.review(candidate_dto)
        
        if ai_output:
            async with async_session() as session:
                review_repo = AIReviewRepository(session)
                saved_review, is_new_review = await review_repo.save_review_if_changed(
                    candidate=candidate_dto,
                    output=ai_output,
                    prompt_version="1.0",
                    schema_version="1.0",
                    model="test-model",
                    model_config_hash="test-hash"
                )
                await session.commit()
                
            assert is_new_review is True
            assert saved_review is not None
    
    await engine.dispose()
