from decimal import Decimal
import pytest
from app.execution.filters import (
    PriceFilter,
    LotSizeFilter,
    NotionalFilter,
    PercentPriceFilter,
    MaxPositionFilter,
    SymbolFilters,
)

def test_price_filter_parse_valid():
    raw = {
        "filterType": "PRICE_FILTER",
        "minPrice": "0.01000000",
        "maxPrice": "1000000.00000000",
        "tickSize": "0.01000000"
    }
    pf = PriceFilter.model_validate(raw)
    assert pf.min_price == Decimal("0.01")
    assert pf.max_price == Decimal("1000000")
    assert pf.tick_size == Decimal("0.01")

def test_price_filter_parse_missing_fields():
    raw = {
        "filterType": "PRICE_FILTER",
        "minPrice": "0.01000000"
    }
    pf = PriceFilter.model_validate(raw)
    assert pf.min_price == Decimal("0.01")
    assert pf.max_price is None
    assert pf.tick_size is None

def test_lot_size_filter_parse_valid():
    raw = {
        "filterType": "LOT_SIZE",
        "minQty": "0.00010000",
        "maxQty": "9000.00000000",
        "stepSize": "0.00010000"
    }
    lf = LotSizeFilter.model_validate(raw)
    assert lf.min_qty == Decimal("0.0001")
    assert lf.max_qty == Decimal("9000")
    assert lf.step_size == Decimal("0.0001")
    
def test_notional_filter_parse_valid():
    raw = {
        "filterType": "NOTIONAL",
        "minNotional": "10.00000000",
        "applyMinToMarket": True,
        "maxNotional": "9000000.00000000",
        "applyMaxToMarket": False,
        "avgPriceMins": 5
    }
    nf = NotionalFilter.model_validate(raw)
    assert nf.min_notional == Decimal("10.0")
    assert nf.apply_min_to_market is True
    assert nf.max_notional == Decimal("9000000.0")
    assert nf.apply_max_to_market is False
    assert nf.avg_price_mins == 5

def test_percent_price_filter_parse_valid():
    raw = {
        "filterType": "PERCENT_PRICE",
        "multiplierUp": "1.2",
        "multiplierDown": "0.8",
        "avgPriceMins": 5
    }
    pp = PercentPriceFilter.model_validate(raw)
    assert pp.multiplier_up == Decimal("1.2")
    assert pp.multiplier_down == Decimal("0.8")
    assert pp.avg_price_mins == 5

def test_max_position_filter_parse_valid():
    raw = {
        "filterType": "MAX_POSITION",
        "maxPosition": "100.0"
    }
    mp = MaxPositionFilter.model_validate(raw)
    assert mp.max_position == Decimal("100.0")

def test_symbol_filters_parse_valid():
    raw_info = {
        "symbol": "BTCUSDT",
        "status": "TRADING",
        "baseAsset": "BTC",
        "quoteAsset": "USDT",
        "filters": [
            {
                "filterType": "PRICE_FILTER",
                "minPrice": "0.01000000",
                "maxPrice": "1000000.00000000",
                "tickSize": "0.01000000"
            },
            {
                "filterType": "LOT_SIZE",
                "minQty": "0.00010000",
                "maxQty": "9000.00000000",
                "stepSize": "0.00010000"
            },
            {
                "filterType": "MIN_NOTIONAL",
                "minNotional": "10.00000000",
                "applyToMarket": True,
                "avgPriceMins": 5
            }
        ]
    }
    
    sf = SymbolFilters.from_exchange_info(raw_info)
    assert sf.symbol == "BTCUSDT"
    assert sf.status == "TRADING"
    assert sf.price_filter is not None
    assert sf.lot_size is not None
    assert sf.min_notional is not None
    
    assert sf.price_filter.min_price == Decimal("0.01")
    assert sf.min_notional.min_notional == Decimal("10.0")
    assert sf.min_notional.apply_to_market is True

def test_symbol_filters_empty():
    raw_info = {
        "symbol": "BTCUSDT",
        "status": "BREAK",
        "baseAsset": "BTC",
        "quoteAsset": "USDT",
        "filters": []
    }
    
    sf = SymbolFilters.from_exchange_info(raw_info)
    assert sf.symbol == "BTCUSDT"
    assert sf.status == "BREAK"
    assert sf.price_filter is None
    assert sf.lot_size is None
    assert sf.min_notional is None
    assert sf.notional is None
    assert sf.percent_price is None
    assert sf.max_position is None
def test_symbol_filters_from_exchange_info_various():
    raw_info = {
        "symbol": "BTCUSDT",
        "status": "TRADING",
        "baseAsset": "BTC",
        "quoteAsset": "USDT",
        "filters": [
            {"filterType": "PERCENT_PRICE_BY_SIDE", "bidMultiplierUp": "1.2", "bidMultiplierDown": "0.8", "askMultiplierUp": "1.2", "askMultiplierDown": "0.8", "avgPriceMins": 5},
            {"filterType": "MARKET_LOT_SIZE", "minQty": "0.0001", "maxQty": "9000", "stepSize": "0.0001"},
            {"filterType": "MAX_NUM_ORDERS", "maxNumOrders": 10},
            {"filterType": "MAX_NUM_ALGO_ORDERS", "maxNumAlgoOrders": 5}
        ]
    }
    sf = SymbolFilters.from_exchange_info(raw_info)
    assert sf.percent_price_by_side is not None
    assert sf.percent_price_by_side.bid_multiplier_up == Decimal("1.2")
    assert sf.market_lot_size is not None
    assert sf.market_lot_size.min_qty == Decimal("0.0001")
    assert sf.max_num_orders is not None
    assert sf.max_num_orders.max_num_orders == 10
    assert sf.max_num_algo_orders is not None
    assert sf.max_num_algo_orders.max_num_algo_orders == 5

def test_symbol_filters_from_exchange_info_invalid_dec():
    raw_info = {
        "symbol": "BTCUSDT",
        "status": "TRADING",
        "baseAsset": "BTC",
        "quoteAsset": "USDT",
        "filters": [
            {"filterType": "PRICE_FILTER", "minPrice": "invalid"}
        ]
    }
    sf = SymbolFilters.from_exchange_info(raw_info)
    assert sf.price_filter.min_price is None

def test_symbol_filters_from_exchange_info_zero_dec():
    raw_info = {
        "symbol": "BTCUSDT",
        "status": "TRADING",
        "baseAsset": "BTC",
        "quoteAsset": "USDT",
        "filters": [
            {"filterType": "PRICE_FILTER", "minPrice": "0"}
        ]
    }
    sf = SymbolFilters.from_exchange_info(raw_info)
    assert sf.price_filter.min_price is None
