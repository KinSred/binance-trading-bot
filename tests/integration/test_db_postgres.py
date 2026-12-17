import os
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.gap import GapRepairRequest, GapRepairStatus
from app.models.market import Candle, MarketSnapshot

# We skip integration tests if no real database URL is provided
DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")
async def test_db_integration_all():
    engine = create_async_engine(DATABASE_URL)
    
    # Create tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        
    async_session = async_sessionmaker(engine, expire_on_commit=False)
    
    async with async_session() as session:
        # Test 1: Precision
        candle = Candle(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            open_time=datetime(2023, 1, 1, 10, 0, tzinfo=UTC),
            close_time=datetime(2023, 1, 1, 10, 15, tzinfo=UTC),
            open=Decimal("16500.12345678"),
            high=Decimal("16600.12345678"),
            low=Decimal("16400.12345678"),
            close=Decimal("16550.12345678"),
            volume=Decimal("100.12345678"),
            is_closed=True
        )
        session.add(candle)
        await session.commit()
        
        await session.refresh(candle)
        assert candle.close == Decimal("16550.12345678")
        
        # Test 2: Market Snapshot Unique Constraints
        snap1 = MarketSnapshot(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            candle_close_time=datetime(2023, 1, 1, 10, 15, tzinfo=UTC),
            indicator_version="1.0.0",
            input_hash="hash1",
            source_candle_updated_at=datetime.now(UTC),
            calculation_revision=1,
            close=Decimal("16550"),
            volume=Decimal("100")
        )
        session.add(snap1)
        await session.commit()
        
        # Add duplicate should raise IntegrityError
        from sqlalchemy.exc import IntegrityError
        snap2 = MarketSnapshot(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            candle_close_time=datetime(2023, 1, 1, 10, 15, tzinfo=UTC),
            indicator_version="1.0.0",
            input_hash="hash2",
            source_candle_updated_at=datetime.now(UTC),
            calculation_revision=1, # SAME REVISION
            close=Decimal("16550"),
            volume=Decimal("100")
        )
        session.add(snap2)
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()
        
        # Test 3: Gap Repair Status
        gap_req = GapRepairRequest(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            expected_close_time=datetime(2023, 1, 1, 10, 30, tzinfo=UTC),
            actual_close_time=datetime(2023, 1, 1, 10, 45, tzinfo=UTC)
        )
        session.add(gap_req)
        await session.commit()
        await session.refresh(gap_req)
        assert gap_req.status == GapRepairStatus.PENDING
        
        # Test 4: Rollback semantics
        candle2 = Candle(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            timeframe="15m",
            open_time=datetime(2023, 1, 1, 11, 0, tzinfo=UTC),
            close_time=datetime(2023, 1, 1, 11, 15, tzinfo=UTC),
            open=Decimal("1"), high=Decimal("2"), low=Decimal("0.5"), close=Decimal("1.5"), volume=Decimal("100"), is_closed=True
        )
        session.add(candle2)
        await session.flush()
        await session.rollback()
        
        # Verify rollback
        from sqlalchemy import select
        res = await session.execute(select(Candle).where(Candle.close_time == datetime(2023, 1, 1, 11, 15, tzinfo=UTC)))
        assert res.scalar_one_or_none() is None
        
    await engine.dispose()

@pytest.mark.integration
@pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")
def test_alembic_migrations():
    import asyncio
    import subprocess
    import sys

    import asyncpg

    async def _reset_public_schema() -> None:
        assert DATABASE_URL is not None
        conn = await asyncpg.connect(DATABASE_URL.replace("+asyncpg", ""))
        try:
            await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        finally:
            await conn.close()

    asyncio.run(_reset_public_schema())

    for args in (["upgrade", "head"], ["downgrade", "base"], ["upgrade", "head"], ["downgrade", "base"]):
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            pytest.fail(f"Alembic {' '.join(args)} failed: {proc.stderr or proc.stdout}")

