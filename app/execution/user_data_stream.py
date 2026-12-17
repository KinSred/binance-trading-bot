import json
import logging
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Basic models for User Data Stream events
# We ignore unknown fields using Pydantic's default extra=ignore behavior

class BalanceUpdate(BaseModel):
    event_type: str = Field(alias="e")
    event_time: int = Field(alias="E")
    asset: str = Field(alias="a")
    balance_delta: str = Field(alias="d")
    clear_time: int = Field(alias="T")
    
class OutboundAccountPosition(BaseModel):
    event_type: str = Field(alias="e")
    event_time: int = Field(alias="E")
    last_account_update: int = Field(alias="u")
    balances: list[dict[str, str]] = Field(alias="B") # list of dicts with 'a', 'f', 'l'
    
class ExecutionReport(BaseModel):
    event_type: str = Field(alias="e")
    event_time: int = Field(alias="E")
    symbol: str = Field(alias="s")
    client_order_id: str = Field(alias="c")
    side: str = Field(alias="S")
    order_type: str = Field(alias="o")
    time_in_force: str = Field(alias="f")
    quantity: str = Field(alias="q")
    price: str = Field(alias="p")
    order_status: str = Field(alias="X")
    order_id: int = Field(alias="i")
    last_filled_qty: str = Field(alias="l")
    cumulative_filled_qty: str = Field(alias="z")
    last_executed_price: str = Field(alias="L")
    commission_amount: str = Field(alias="n")
    commission_asset: str | None = Field(None, alias="N")
    trade_time: int = Field(alias="T")
    trade_id: int = Field(alias="t")
    
class UserDataStreamParser:
    """
    Parses messages from the Binance User Data Stream.
    Does not crash on unknown events or fields.
    """
    def __init__(self) -> None:
        self.handlers: dict[str, Callable[[Any], Any]] = {}

    def register_handler(self, event_type: str, handler: Callable[[Any], Any]) -> None:
        self.handlers[event_type] = handler
        
    def parse_message(self, message: str | bytes) -> None:
        try:
            if isinstance(message, bytes):
                message = message.decode('utf-8')
                
            data = json.loads(message)
            
            event_type = data.get("e")
            if not event_type:
                logger.warning(f"Received user data stream message without event type: {data}")
                return
                
            handler = self.handlers.get(event_type)
            if not handler:
                logger.debug(f"Unhandled user data stream event type: {event_type}")
                return
                
            event: OutboundAccountPosition | BalanceUpdate | ExecutionReport
            if event_type == "outboundAccountPosition":
                event = OutboundAccountPosition(**data)
            elif event_type == "balanceUpdate":
                event = BalanceUpdate(**data)
            elif event_type == "executionReport":
                event = ExecutionReport(**data)
            elif event_type == "listStatus":
                # Not used in Phase 5A, but supported by exchange
                return
            else:
                logger.debug(f"Event type {event_type} registered but no model defined")
                return
                
            # Dispatch to handler
            handler(event)
            
        except json.JSONDecodeError:
            logger.error("Failed to decode user data stream message as JSON")
        except Exception as e:
            logger.error(f"Error parsing user data stream message: {e}", exc_info=True)
