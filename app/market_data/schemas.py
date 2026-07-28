from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.market_data.enums import CandleValidationCode


class CandleDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    exchange: str
    symbol: str
    timeframe: str
    open_time: datetime
    close_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    quote_volume: Decimal | None = None
    trade_count: int | None = None
    taker_buy_base_volume: Decimal | None = None
    taker_buy_quote_volume: Decimal | None = None
    is_closed: bool
    source: str
    received_at: datetime

class ValidationResult(BaseModel):
    is_valid: bool
    code: CandleValidationCode
    warnings: list[str] = Field(default_factory=list)
    candle: CandleDTO | None = None
