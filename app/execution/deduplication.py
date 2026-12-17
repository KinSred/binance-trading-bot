import logging
from typing import Any, cast

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import IdempotencyKey

logger = logging.getLogger(__name__)

class DeduplicationService:
    """
    Handles idempotency for incoming Webhooks and WebSocket user data events.
    Persists keys to Postgres to ensure we don't process the same event twice.
    """
    
    @staticmethod
    def build_execution_report_key(account: str, symbol: str, order_id: str, execution_id: str, execution_type: str, transaction_time: int) -> str:
        return f"{account}_er_{symbol}_{order_id}_{execution_id}_{execution_type}_{transaction_time}"
        
    @staticmethod
    def build_balance_update_key(account: str, asset: str, clear_time: int, event_time: int, delta: str) -> str:
        return f"{account}_bu_{asset}_{clear_time}_{event_time}_{delta}"
        
    @staticmethod
    def build_outbound_position_key(account: str, event_time: int, balance_hash: str) -> str:
        return f"{account}_oap_{event_time}_{balance_hash}"

    @staticmethod
    async def insert_idempotency_key(session: AsyncSession, key: str) -> bool:
        """
        Inserts an idempotency key using ON CONFLICT DO NOTHING within the current transaction.
        Returns True if the key was inserted (new event), False if it was ignored (duplicate).
        The caller MUST commit the session for the key to be saved along with the business effects.
        """
        stmt = insert(IdempotencyKey).values(idempotency_key=key).on_conflict_do_nothing()
        result = await session.execute(stmt)
        
        # If rowcount is 1, it was inserted. If 0, it was a conflict (duplicate).
        if cast(Any, result).rowcount == 0:
            logger.debug(f"Idempotency key {key} already exists. Event is a duplicate.")
            return False
            
        logger.debug(f"Idempotency key {key} inserted.")
        return True
