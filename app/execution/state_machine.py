import logging
from typing import Any

from httpx import HTTPStatusError
from sqlalchemy import select

from app.core.metrics import _default_metrics
from app.execution.gateway import BinanceSpotGateway
from app.models.outbox import OutboxEvent
from app.models.system import AuditEvent
from app.models.trading_workflow import ExecutionIntent

logger = logging.getLogger(__name__)

class TestOrderStateMachine:
    """
    Handles the state transitions for ExecutionIntents in Phase 5A (Validation Only).
    """
    def __init__(self, session_maker: Any, gateway: BinanceSpotGateway) -> None:
        self.session_maker = session_maker
        self.gateway = gateway
        
    async def process_intent(self, intent_id: str, proposal_details: dict[str, Any]) -> str:
        """
        Process an ExecutionIntent safely using two transactions.
        1. Lock and set state to TEST_ORDER_SUBMITTING
        2. Execute HTTP call to Binance outside transaction
        3. Lock and set state to final (VALIDATED, REJECTED, UNKNOWN) and emit outbox.
        """
        # Transaction 1: Mark as submitting
        async with self.session_maker() as session:
            stmt = select(ExecutionIntent).where(ExecutionIntent.id == intent_id).with_for_update()
            intent = (await session.execute(stmt)).scalar_one_or_none()
            
            if not intent:
                raise ValueError(f"ExecutionIntent {intent_id} not found")
                
            if intent.status != "READY_FOR_TEST_ORDER":
                logger.warning(f"Intent {intent_id} is in state {intent.status}, expected READY_FOR_TEST_ORDER")
                return str(intent.status)
                
            intent.status = "TEST_ORDER_SUBMITTING"
            intent.version += 1
            await session.commit()

        # Step 2: Make the HTTP call outside the DB transaction lock
        # Construct order params
        params = {
            "symbol": proposal_details["symbol"],
            "side": proposal_details["side"],
            "type": proposal_details["order_type"],
            "newClientOrderId": intent.client_order_id,
            "recvWindow": 5000,
        }
        
        if "quantity" in proposal_details:
            params["quantity"] = f"{proposal_details['quantity']:.8f}".rstrip("0").rstrip(".")
            
        if proposal_details.get("order_type") in ["LIMIT", "STOP_LOSS_LIMIT", "TAKE_PROFIT_LIMIT"]:
            if "entry_price" in proposal_details:
                params["price"] = f"{proposal_details['entry_price']:.8f}".rstrip("0").rstrip(".")
                
        if proposal_details.get("order_type") in ["STOP_LOSS", "STOP_LOSS_LIMIT"]:
            if "stop_loss_price" in proposal_details:
                params["stopPrice"] = f"{proposal_details['stop_loss_price']:.8f}".rstrip("0").rstrip(".")
                
        final_state = "UNKNOWN"
        error_msg = None
        
        try:
            await self.gateway.test_new_order(params)
            final_state = "TEST_ORDER_VALIDATED"
            _default_metrics.increment_counter("test_order_validations_total")
        except HTTPStatusError as e:
            # Exchange returned an error
            final_state = "TEST_ORDER_REJECTED"
            _default_metrics.increment_counter("test_order_rejections_total")
            error_msg = str(e)
            try:
                err_data = e.response.json()
                error_msg = err_data.get("msg", str(e))
            except Exception:
                pass
        except Exception as e:
            # Network error or timeout -> UNKNOWN state
            final_state = "UNKNOWN"
            error_msg = f"Network or timeout error: {str(e)}"
            
        # Transaction 3: Finalize state
        async with self.session_maker() as session:
            stmt = select(ExecutionIntent).where(ExecutionIntent.id == intent_id).with_for_update()
            intent = (await session.execute(stmt)).scalar_one_or_none()
            
            if not intent or intent.status != "TEST_ORDER_SUBMITTING":
                # State was mutated concurrently or missing, shouldn't happen unless manual intervention
                return str(intent.status) if intent else "MISSING"
                
            intent.status = final_state
            intent.last_error = error_msg
            intent.version += 1
            
            audit = AuditEvent(
                action=f"INTENT_{final_state}",
                user_id="SYSTEM",
                details={"intent_id": intent_id, "error": error_msg}
            )
            session.add(audit)
            
            # Emit outbox event
            outbox = OutboxEvent(
                aggregate_type="ExecutionIntent",
                aggregate_id=str(intent.id),
                event_type=f"Intent{final_state}",
                payload={"error": error_msg, "client_order_id": intent.client_order_id},
                idempotency_key=f"intent_{final_state}_{intent.id}_{intent.version}"
            )
            session.add(outbox)
            
            await session.commit()
            
        return final_state
