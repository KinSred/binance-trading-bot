from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


# Context DTOs for dynamic filter validation
class DynamicPriceReference(BaseModel):
    symbol: str
    reference_price: Decimal
    weighted_average_price: Decimal | None = None
    avg_price_mins: int | None = None
    captured_at: datetime
    source: str

class AccountPositionContext(BaseModel):
    base_asset: str
    free_base_balance: Decimal
    locked_base_balance: Decimal
    open_buy_quantity: Decimal
    captured_at: datetime

# Filter Models
class PriceFilter(BaseModel):
    min_price: Decimal | None = Field(default=None, alias="minPrice")
    max_price: Decimal | None = Field(default=None, alias="maxPrice")
    tick_size: Decimal | None = Field(default=None, alias="tickSize")

class PercentPriceFilter(BaseModel):
    multiplier_up: Decimal | None = Field(default=None, alias="multiplierUp")
    multiplier_down: Decimal | None = Field(default=None, alias="multiplierDown")
    avg_price_mins: int | None = Field(default=None, alias="avgPriceMins")

class PercentPriceBySideFilter(BaseModel):
    bid_multiplier_up: Decimal | None = Field(default=None, alias="bidMultiplierUp")
    bid_multiplier_down: Decimal | None = Field(default=None, alias="bidMultiplierDown")
    ask_multiplier_up: Decimal | None = Field(default=None, alias="askMultiplierUp")
    ask_multiplier_down: Decimal | None = Field(default=None, alias="askMultiplierDown")
    avg_price_mins: int | None = Field(default=None, alias="avgPriceMins")

class LotSizeFilter(BaseModel):
    min_qty: Decimal | None = Field(default=None, alias="minQty")
    max_qty: Decimal | None = Field(default=None, alias="maxQty")
    step_size: Decimal | None = Field(default=None, alias="stepSize")

class MarketLotSizeFilter(BaseModel):
    min_qty: Decimal | None = Field(default=None, alias="minQty")
    max_qty: Decimal | None = Field(default=None, alias="maxQty")
    step_size: Decimal | None = Field(default=None, alias="stepSize")

class MinNotionalFilter(BaseModel):
    min_notional: Decimal | None = Field(default=None, alias="minNotional")
    apply_to_market: bool = Field(default=False, alias="applyToMarket")
    avg_price_mins: int | None = Field(default=None, alias="avgPriceMins")

class NotionalFilter(BaseModel):
    min_notional: Decimal | None = Field(default=None, alias="minNotional")
    apply_min_to_market: bool = Field(default=False, alias="applyMinToMarket")
    max_notional: Decimal | None = Field(default=None, alias="maxNotional")
    apply_max_to_market: bool = Field(default=False, alias="applyMaxToMarket")
    avg_price_mins: int | None = Field(default=None, alias="avgPriceMins")

class MaxNumOrdersFilter(BaseModel):
    max_num_orders: int | None = Field(default=None, alias="maxNumOrders")

class MaxNumAlgoOrdersFilter(BaseModel):
    max_num_algo_orders: int | None = Field(default=None, alias="maxNumAlgoOrders")

class MaxPositionFilter(BaseModel):
    max_position: Decimal | None = Field(default=None, alias="maxPosition")

class SymbolFilters(BaseModel):
    symbol: str
    status: str
    base_asset: str = Field(alias="baseAsset")
    quote_asset: str = Field(alias="quoteAsset")
    
    price_filter: PriceFilter | None = None
    percent_price: PercentPriceFilter | None = None
    percent_price_by_side: PercentPriceBySideFilter | None = None
    lot_size: LotSizeFilter | None = None
    market_lot_size: MarketLotSizeFilter | None = None
    min_notional: MinNotionalFilter | None = None
    notional: NotionalFilter | None = None
    max_num_orders: MaxNumOrdersFilter | None = None
    max_num_algo_orders: MaxNumAlgoOrdersFilter | None = None
    max_position: MaxPositionFilter | None = None
    
    raw_filters: list[dict[str, Any]] = Field(default_factory=list)
    
    @classmethod
    def from_exchange_info(cls, symbol_data: dict[str, Any]) -> "SymbolFilters":
        filters = symbol_data.get("filters", [])

        parsed: dict[str, Any] = {}

        def _dec(v: Any) -> Decimal | None:
            if v is None:
                return None
            try:
                d = Decimal(str(v))
                return None if d == Decimal("0") else d  # Zero mapping to None semantics if disabled
            except Exception:
                return None

        # Custom assignment handles zero mapping where a filter rule is disabled by zero
        for f in filters:
            t = f.get("filterType")
            if t == "PRICE_FILTER":
                parsed["price_filter"] = PriceFilter(
                    minPrice=_dec(f.get("minPrice")),
                    maxPrice=_dec(f.get("maxPrice")),
                    tickSize=_dec(f.get("tickSize"))
                )
            elif t == "PERCENT_PRICE":
                parsed["percent_price"] = PercentPriceFilter(
                    multiplierUp=_dec(f.get("multiplierUp")),
                    multiplierDown=_dec(f.get("multiplierDown")),
                    avgPriceMins=f.get("avgPriceMins")
                )
            elif t == "PERCENT_PRICE_BY_SIDE":
                parsed["percent_price_by_side"] = PercentPriceBySideFilter(
                    bidMultiplierUp=_dec(f.get("bidMultiplierUp")),
                    bidMultiplierDown=_dec(f.get("bidMultiplierDown")),
                    askMultiplierUp=_dec(f.get("askMultiplierUp")),
                    askMultiplierDown=_dec(f.get("askMultiplierDown")),
                    avgPriceMins=f.get("avgPriceMins")
                )
            elif t == "LOT_SIZE":
                parsed["lot_size"] = LotSizeFilter(
                    minQty=_dec(f.get("minQty")),
                    maxQty=_dec(f.get("maxQty")),
                    stepSize=_dec(f.get("stepSize"))
                )
            elif t == "MARKET_LOT_SIZE":
                parsed["market_lot_size"] = MarketLotSizeFilter(
                    minQty=_dec(f.get("minQty")),
                    maxQty=_dec(f.get("maxQty")),
                    stepSize=_dec(f.get("stepSize"))
                )
            elif t == "MIN_NOTIONAL":
                parsed["min_notional"] = MinNotionalFilter(
                    minNotional=_dec(f.get("minNotional")),
                    applyToMarket=f.get("applyToMarket", False),
                    avgPriceMins=f.get("avgPriceMins")
                )
            elif t == "NOTIONAL":
                parsed["notional"] = NotionalFilter(
                    minNotional=_dec(f.get("minNotional")),
                    applyMinToMarket=f.get("applyMinToMarket", False),
                    maxNotional=_dec(f.get("maxNotional")),
                    applyMaxToMarket=f.get("applyMaxToMarket", False),
                    avgPriceMins=f.get("avgPriceMins")
                )
            elif t == "MAX_NUM_ORDERS":
                parsed["max_num_orders"] = MaxNumOrdersFilter(
                    maxNumOrders=f.get("maxNumOrders")
                )
            elif t == "MAX_NUM_ALGO_ORDERS":
                parsed["max_num_algo_orders"] = MaxNumAlgoOrdersFilter(
                    maxNumAlgoOrders=f.get("maxNumAlgoOrders")
                )
            elif t == "MAX_POSITION":
                parsed["max_position"] = MaxPositionFilter(
                    maxPosition=_dec(f.get("maxPosition"))
                )

        return cls(
            symbol=symbol_data["symbol"],
            status=symbol_data["status"],
            baseAsset=symbol_data["baseAsset"],
            quoteAsset=symbol_data["quoteAsset"],
            raw_filters=filters,
            **parsed
        )
