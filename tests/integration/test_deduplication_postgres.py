import pytest
import os
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text
from app.models.system import IdempotencyKey
from app.db.base import Base
from app.execution.deduplication import DeduplicationService

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

@pytest.mark.postgres_integration
@pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL not set")
class TestPostgresDeduplication:
    
    @pytest.fixture(autouse=True)
    async def setup_db(self):
        self.engine = create_async_engine(DATABASE_URL, echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            
        self.async_session = sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )
        
        yield
        
        async with self.engine.begin() as conn:
            await conn.execute(text("TRUNCATE TABLE idempotency_keys CASCADE;"))
            
        await self.engine.dispose()

    @pytest.mark.asyncio
    async def test_duplicate_event_fails(self):
        async with self.async_session() as session:
            key = DeduplicationService.build_execution_report_key("acc1", "BTCUSDT", "1", "1", "NEW", 123456789)
            
            # First insert should succeed
            is_new = await DeduplicationService.insert_idempotency_key(session, key)
            assert is_new is True
            await session.commit()
            
            # Second insert should fail due to ON CONFLICT DO NOTHING
            is_new_again = await DeduplicationService.insert_idempotency_key(session, key)
            assert is_new_again is False
            await session.commit()
            
    @pytest.mark.asyncio
    async def test_failure_rolls_back_key(self):
        async with self.async_session() as session:
            key = DeduplicationService.build_execution_report_key("acc1", "BTCUSDT", "2", "2", "NEW", 123456789)
            
            # Start transaction, insert key
            is_new = await DeduplicationService.insert_idempotency_key(session, key)
            assert is_new is True
            
            # Simulate a business failure that rolls back the transaction
            await session.rollback()
            
        # Re-connect and retry the same key
        async with self.async_session() as session2:
            is_new_again = await DeduplicationService.insert_idempotency_key(session2, key)
            # Should succeed because the first one rolled back
            assert is_new_again is True
            await session2.commit()
            
    @pytest.mark.asyncio
    async def test_concurrent_deduplication(self):
        key = DeduplicationService.build_execution_report_key("acc1", "BTCUSDT", "3", "3", "NEW", 123456789)
        
        async def try_insert():
            async with self.async_session() as session:
                is_new = await DeduplicationService.insert_idempotency_key(session, key)
                await session.commit()
                return is_new
                
        # Run 5 concurrent attempts
        results = await asyncio.gather(*(try_insert() for _ in range(5)))
        
        # Exactly one should be True, the rest False
        assert results.count(True) == 1
        assert results.count(False) == 4
