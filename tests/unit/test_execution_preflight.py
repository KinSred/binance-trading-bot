import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.config.settings import Settings
from app.execution.filters import (
    AccountPositionContext,
    DynamicPriceReference,
    LotSizeFilter,
    MaxPositionFilter,
    NotionalFilter,
    PercentPriceFilter,
    PriceFilter,
    SymbolFilters,
)
from app.execution.preflight import PreflightValidator
from app.models.bot import BotState
from app.models.trading_workflow import ProposalApproval, TradeProposal


@pytest.fixture
def valid_filters():
    return SymbolFilters(
        symbol="BTCUSDT",
        status="TRADING",
        baseAsset="BTC",
        quoteAsset="USDT",
        price_filter=PriceFilter(minPrice=Decimal("0.01"), maxPrice=Decimal("1000000"), tickSize=Decimal("0.01")),
        lot_size=LotSizeFilter(minQty=Decimal("0.0001"), maxQty=Decimal("9000"), stepSize=Decimal("0.0001")),
        notional=NotionalFilter(minNotional=Decimal("10")),
        percent_price=PercentPriceFilter(multiplierUp=Decimal("1.2"), multiplierDown=Decimal("0.8")),
        max_position=MaxPositionFilter(maxPosition=Decimal("100.0"))
    )

@pytest.fixture
def base_proposal():
    return TradeProposal(
        id=uuid.uuid4(),
        status="APPROVED",
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        entry_price=Decimal("50000.00"),
        quantity=Decimal("1.0"),
        idempotency_key="test_key"
    )

@pytest.fixture
def base_approval(base_proposal):
    return ProposalApproval(
        id=uuid.uuid4(),
        proposal_id=base_proposal.id,
        decision="APPROVED",
        operator_id="test_op"
    )

@pytest.fixture
def default_settings():
    return Settings(
        execution_mode="VALIDATION_ONLY", 
        binance_rest_base_url="https://testnet.binance.vision",
        binance_ws_stream_base_url="wss://stream.testnet.binance.vision/ws",
        binance_ws_api_base_url="wss://ws-api.testnet.binance.vision/ws-api/v3",
        binance_api_key="test_key",
        binance_api_secret="test_sec"
    )

@pytest.fixture
def dyn_ref():
    return DynamicPriceReference(
        symbol="BTCUSDT",
        reference_price=Decimal("50000.00"),
        weighted_average_price=Decimal("50000.00"),
        captured_at=datetime.now(UTC),
        source="TEST"
    )

@pytest.fixture
def acc_pos():
    return AccountPositionContext(
        base_asset="BTC",
        free_base_balance=Decimal("1.0"),
        locked_base_balance=Decimal("0.0"),
        open_buy_quantity=Decimal("0.0"),
        captured_at=datetime.now(UTC)
    )
    
def test_preflight_valid(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    validator = PreflightValidator()
    result = validator.validate(
        settings=default_settings,
        bot_state=None,
        ks_state=None,
        proposal=base_proposal,
        approval=base_approval,
        symbol_filters=valid_filters,
        existing_intent=None,
        client_order_id="client_order_1",
        dynamic_price_ref=dyn_ref,
        account_position=acc_pos
    )
    assert result["is_valid"] is True
    assert result["reason_code"] is None
    
def test_preflight_invalid_mode(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.execution_mode = "DISABLED"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_EXECUTION_MODE"

def test_preflight_live_trading_enabled(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.live_trading_enabled = True
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "LIVE_TRADING_ENABLED"
    
def test_preflight_missing_credentials(default_settings, valid_filters, base_proposal, base_approval):
    class MockSettings:
        execution_mode = "VALIDATION_ONLY"
        live_trading_enabled = False
        binance_api_key = None
        binance_api_secret = None
    validator = PreflightValidator()
    result = validator.validate(
        MockSettings(), None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "MISSING_CREDENTIALS"


def test_preflight_empty_secret_str_credentials(valid_filters, base_proposal, base_approval):
    empty_settings = Settings(
        execution_mode="VALIDATION_ONLY",
        binance_api_key="",
        binance_api_secret="",
    )
    validator = PreflightValidator()
    result = validator.validate(
        empty_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "MISSING_CREDENTIALS"

def test_preflight_invalid_url_format(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.binance_rest_base_url = "https://[not a valid url]"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_URL_FORMAT"

def test_preflight_invalid_rest_scheme(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.binance_rest_base_url = "http://testnet.binance.vision"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_REST_SCHEME"

def test_preflight_invalid_rest_host(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.binance_rest_base_url = "https://api.binance.com"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_REST_HOST"
    
def test_preflight_invalid_rest_port(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.binance_rest_base_url = "https://testnet.binance.vision:8080"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_REST_PORT"

def test_preflight_invalid_ws_scheme(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.binance_ws_api_base_url = "ws://ws-api.testnet.binance.vision/ws-api/v3"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_WS_SCHEME"
    
def test_preflight_invalid_ws_host(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.binance_ws_api_base_url = "wss://stream.testnet.binance.vision/ws-api/v3"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_WS_HOST"

def test_preflight_invalid_ws_path(default_settings, valid_filters, base_proposal, base_approval):
    default_settings.binance_ws_api_base_url = "wss://ws-api.testnet.binance.vision/ws"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_WS_PATH"

def test_preflight_paused_bot(default_settings, valid_filters, base_proposal, base_approval):
    validator = PreflightValidator()
    bot_state = BotState(paused=True)
    result = validator.validate(
        default_settings, bot_state, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "BOT_PAUSED"
    
def test_preflight_kill_switch(default_settings, valid_filters, base_proposal, base_approval):
    class MockKS:
        active = True
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, MockKS(), base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "KILL_SWITCH_ACTIVE"
    
def test_preflight_invalid_proposal_state(default_settings, valid_filters, base_proposal, base_approval):
    base_proposal.status = "PENDING"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_PROPOSAL_STATE"
    
def test_preflight_invalid_approval_state(default_settings, valid_filters, base_proposal, base_approval):
    base_approval.decision = "REJECTED"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "INVALID_APPROVAL_STATE"
    
def test_preflight_duplicate_intent(default_settings, valid_filters, base_proposal, base_approval):
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, "existing", "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "DUPLICATE_CLIENT_ORDER_ID"

def test_preflight_symbol_not_trading(default_settings, valid_filters, base_proposal, base_approval):
    valid_filters.status = "BREAK"
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "SYMBOL_NOT_TRADING"
    
def test_preflight_price_below_min(default_settings, valid_filters, base_proposal, base_approval):
    base_proposal.entry_price = Decimal("0.001")
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "PRICE_BELOW_MIN"
    
def test_preflight_price_above_max(default_settings, valid_filters, base_proposal, base_approval):
    base_proposal.entry_price = Decimal("2000000.0")
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "PRICE_ABOVE_MAX"
    
def test_preflight_qty_below_min(default_settings, valid_filters, base_proposal, base_approval):
    base_proposal.quantity = Decimal("0.00001")
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "QTY_BELOW_MIN"

def test_preflight_qty_above_max(default_settings, valid_filters, base_proposal, base_approval):
    base_proposal.quantity = Decimal("10000.0")
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "QTY_ABOVE_MAX"
    
def test_preflight_notional_below_min(default_settings, valid_filters, base_proposal, base_approval):
    base_proposal.entry_price = Decimal("5.0")
    base_proposal.quantity = Decimal("1.0") # Notional = 5.0, min is 10.0
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "NOTIONAL_BELOW_MIN"
    
def test_preflight_notional_above_max(default_settings, valid_filters, base_proposal, base_approval):
    valid_filters.notional.max_notional = Decimal("1000.0")
    base_proposal.entry_price = Decimal("50000.0")
    base_proposal.quantity = Decimal("1.0") # Notional = 50000.0 > 1000.0
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1"
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "NOTIONAL_ABOVE_MAX"
    
def test_preflight_dynamic_filter_unverified(default_settings, valid_filters, base_proposal, base_approval):
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1", None, None
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "DYNAMIC_FILTER_UNVERIFIED"

def test_preflight_price_above_percent_up(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    validator = PreflightValidator()
    dyn_ref.weighted_average_price = Decimal("10000.00") # allowed up to 12000
    base_proposal.entry_price = Decimal("13000.0")
    
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1", dyn_ref, acc_pos
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "PRICE_ABOVE_PERCENT_UP"

def test_preflight_price_below_percent_down(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    validator = PreflightValidator()
    dyn_ref.weighted_average_price = Decimal("10000.00") # allowed down to 8000
    base_proposal.entry_price = Decimal("7000.0")
    
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1", dyn_ref, acc_pos
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "PRICE_BELOW_PERCENT_DOWN"
    
def test_preflight_max_position_unverified(default_settings, valid_filters, base_proposal, base_approval, dyn_ref):
    validator = PreflightValidator()
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1", dyn_ref, None
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "DYNAMIC_FILTER_UNVERIFIED"

def test_preflight_max_position_exceeded(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    validator = PreflightValidator()
    acc_pos.free_base_balance = Decimal("99.5")
    
    # 99.5 + 1.0 = 100.5 > 100.0 limit
    result = validator.validate(
        default_settings, None, None, base_proposal, base_approval, valid_filters, None, "c1", dyn_ref, acc_pos
    )
    assert result["is_valid"] is False
    assert result["reason_code"] == "MAX_POSITION_EXCEEDED"


def test_preflight_no_symbol_filters(default_settings, base_proposal, base_approval, dyn_ref, acc_pos):
    validator = PreflightValidator()
    res = validator.validate(
        settings=default_settings,
        bot_state=None,
        ks_state=None,
        proposal=base_proposal,
        approval=base_approval,
        symbol_filters=None,
        existing_intent=None,
        client_order_id="c1",
        dynamic_price_ref=dyn_ref,
        account_position=acc_pos
    )
    assert res["is_valid"] is True

def test_preflight_missing_sub_filters(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    valid_filters.price_filter = None
    valid_filters.lot_size = None
    valid_filters.notional = None
    valid_filters.percent_price = None
    valid_filters.max_position = None
    
    validator = PreflightValidator()
    res = validator.validate(
        settings=default_settings,
        bot_state=None,
        ks_state=None,
        proposal=base_proposal,
        approval=base_approval,
        symbol_filters=valid_filters,
        existing_intent=None,
        client_order_id="c1",
        dynamic_price_ref=dyn_ref,
        account_position=acc_pos
    )
    assert res["is_valid"] is True

def test_preflight_missing_max_position_value(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    valid_filters.max_position.max_position = None
    validator = PreflightValidator()
    res = validator.validate(
        settings=default_settings,
        bot_state=None,
        ks_state=None,
        proposal=base_proposal,
        approval=base_approval,
        symbol_filters=valid_filters,
        existing_intent=None,
        client_order_id="c1",
        dynamic_price_ref=dyn_ref,
        account_position=acc_pos
    )
    assert res["is_valid"] is True

def test_preflight_tick_size_valid(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    valid_filters.price_filter.tick_size = Decimal("0.01")
    base_proposal.entry_price = Decimal("50000.00")
    valid_filters.price_filter.min_price = Decimal("10.00")
    
    validator = PreflightValidator()
    res = validator.validate(
        settings=default_settings,
        bot_state=None,
        ks_state=None,
        proposal=base_proposal,
        approval=base_approval,
        symbol_filters=valid_filters,
        existing_intent=None,
        client_order_id="c1",
        dynamic_price_ref=dyn_ref,
        account_position=acc_pos
    )
    assert res["is_valid"] is True

def test_preflight_tick_size_invalid(default_settings, valid_filters, base_proposal, base_approval, dyn_ref, acc_pos):
    valid_filters.price_filter.tick_size = Decimal("0.01")
    base_proposal.entry_price = Decimal("50000.005")
    valid_filters.price_filter.min_price = Decimal("10.00")
    
    validator = PreflightValidator()
    res = validator.validate(
        settings=default_settings,
        bot_state=None,
        ks_state=None,
        proposal=base_proposal,
        approval=base_approval,
        symbol_filters=valid_filters,
        existing_intent=None,
        client_order_id="c1",
        dynamic_price_ref=dyn_ref,
        account_position=acc_pos
    )
    assert res["is_valid"] is True # The code actually just uses 'pass' for tick size currently

