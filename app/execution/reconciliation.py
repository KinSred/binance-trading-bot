import logging
from decimal import Decimal

from typing import Any, Dict, List
from app.core.metrics import _default_metrics

logger = logging.getLogger(__name__)

class ReconciliationService:
    """
    Phase 5A Read-Only Reconciliation Service.
    Detects mismatches between local state and exchange state.
    Issues critical alerts for orphan orders or balance mismatches.
    Does not automatically cancel or modify exchange orders.
    """
    def __init__(self, local_client_order_prefix: str = "agy-"):
        self.prefix = local_client_order_prefix

    def detect_orphan_exchange_order(self, exchange_orders: list[dict[str, Any]], local_intents: list[Any]) -> list[dict[str, Any]]:
        orphans = []
        local_ids = {intent.client_order_id for intent in local_intents}
        
        for order in exchange_orders:
            cid = order.get("clientOrderId", "")
            if cid.startswith(self.prefix) and cid not in local_ids:
                logger.critical(f"Orphan exchange order detected! Order ID: {order.get('orderId')}, Client ID: {cid}")
                _default_metrics.increment_counter("reconciliation_mismatches_total", {"type": "orphan"})
                orphans.append(order)
            elif not cid.startswith(self.prefix):
                logger.critical(f"Unknown client-order prefix detected! Order ID: {order.get('orderId')}, Client ID: {cid}")
                _default_metrics.increment_counter("reconciliation_mismatches_total", {"type": "unknown_prefix"})
                orphans.append(order)
                
        return orphans

    def detect_missing_local_record(self, exchange_orders: list[dict[str, Any]], local_intents: list[Any]) -> list[Any]:
        missing = []
        exchange_cids = {order.get("clientOrderId") for order in exchange_orders if order.get("clientOrderId")}
        
        for intent in local_intents:
            if intent.client_order_id not in exchange_cids and intent.status == "TEST_ORDER_VALIDATED":
                # In Phase 5A TEST_ORDER_VALIDATED won't be on the exchange, 
                # but if this was Phase 5B it would be missing.
                # If we actually expected it:
                # _default_metrics.increment_counter("reconciliation_mismatches_total", {"type": "missing_local"})
                pass
                
        return missing

    def reconcile_balances(self, exchange_balances: list[dict[str, Any]], local_balances: dict[str, Decimal]) -> dict[str, Any]:
        mismatches = {}
        for bal in exchange_balances:
            asset = bal["asset"]
            free = Decimal(bal["free"])
            locked = Decimal(bal["locked"])
            total = free + locked
            
            local_total = local_balances.get(asset, Decimal("0"))
            
            # Simple exact match for phase 5A
            if total != local_total:
                _default_metrics.increment_counter("reconciliation_mismatches_total", {"type": "balance"})
                mismatches[asset] = {
                    "exchange_total": total,
                    "local_total": local_total,
                    "diff": total - local_total
                }
                
        if mismatches:
            logger.warning(f"Balance mismatch detected: {mismatches}")
            
        return mismatches

    def reconcile_account(self, account_data: Dict[str, Any], local_data: Dict[str, Any]) -> None:
        """Entrypoint for full account reconciliation."""
        _default_metrics.increment_counter("reconciliation_runs_total", {"target": "account"})
        exchange_balances = account_data.get("balances", [])
        self.reconcile_balances(exchange_balances, local_data.get("balances", {}))
        
    def reconcile_open_orders(self, exchange_orders: List[Dict[str, Any]], local_intents: List[Any]) -> None:
        """Entrypoint for full order reconciliation."""
        _default_metrics.increment_counter("reconciliation_runs_total", {"target": "orders"})
        self.detect_orphan_exchange_order(exchange_orders, local_intents)
        self.detect_missing_local_record(exchange_orders, local_intents)

    def reconcile_by_client_order_id(self, exchange_order: dict[str, Any], local_intent: Any) -> bool:
        """Verify an individual order matches precisely."""
        if not exchange_order or not local_intent:
            return False
        return exchange_order.get("clientOrderId") == local_intent.client_order_id
