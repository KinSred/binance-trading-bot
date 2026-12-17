from unittest.mock import MagicMock

import pytest

from app.execution.reconciliation import ReconciliationService


@pytest.fixture
def service():
    return ReconciliationService(local_client_order_prefix="agy-")
    
def test_reconcile_balances_no_mismatch(service):
    exchange = [{"asset": "BTC", "free": "1.0", "locked": "0.0"}]
    from decimal import Decimal
    local = {"BTC": Decimal("1.0")}
    mismatches = service.reconcile_balances(exchange, local)
    assert not mismatches
    
def test_reconcile_balances_mismatch(service):
    exchange = [{"asset": "BTC", "free": "1.5", "locked": "0.0"}]
    from decimal import Decimal
    local = {"BTC": Decimal("1.0")}
    mismatches = service.reconcile_balances(exchange, local)
    assert "BTC" in mismatches
    assert mismatches["BTC"]["diff"] == 0.5
    
def test_reconcile_orders_orphan_alert(service):
    exchange_orders = [
        {"orderId": 1, "clientOrderId": "agy-unknown-123"},
        {"orderId": 2, "clientOrderId": "other-prefix-456"}
    ]
    local_intents = []
    
    orphans = service.detect_orphan_exchange_order(exchange_orders, local_intents)
    assert len(orphans) == 2
    
def test_reconcile_missing_local(service):
    exchange_orders = []
    intent = MagicMock()
    intent.client_order_id = "agy-valid-123"
    intent.status = "TEST_ORDER_VALIDATED"
    
    local_intents = [intent]
    missing = service.detect_missing_local_record(exchange_orders, local_intents)
    
    # In Phase 5A TEST_ORDER_VALIDATED are not on exchange, so we don't alert on this.
    assert len(missing) == 0

def test_detect_known_exchange_order():
    svc = ReconciliationService()
    intent = MagicMock()
    intent.client_order_id = "agy-known"
    
    orphans = svc.detect_orphan_exchange_order(
        [{"orderId": 1, "clientOrderId": "agy-known"}],
        [intent]
    )
    assert len(orphans) == 0

def test_missing_local_record_present_or_wrong_state():
    svc = ReconciliationService()
    intent1 = MagicMock()
    intent1.client_order_id = "agy-1"
    intent1.status = "TEST_ORDER_VALIDATED"
    
    intent2 = MagicMock()
    intent2.client_order_id = "agy-2"
    intent2.status = "UNKNOWN"
    
    missing = svc.detect_missing_local_record(
        [{"clientOrderId": "agy-1"}],
        [intent1, intent2]
    )
    assert len(missing) == 0

def test_reconcile_account():
    svc = ReconciliationService()
    svc.reconcile_account({"balances": []}, {"balances": {}})

def test_reconcile_open_orders():
    svc = ReconciliationService()
    svc.reconcile_open_orders([], [])

def test_reconcile_by_client_order_id():
    svc = ReconciliationService()
    intent = MagicMock()
    intent.client_order_id = "agy-123"
    
    assert svc.reconcile_by_client_order_id({"clientOrderId": "agy-123"}, intent) is True
    assert svc.reconcile_by_client_order_id(None, intent) is False
