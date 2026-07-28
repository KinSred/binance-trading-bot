from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.market_data.candle_mapper import CandleMapper
from app.market_data.candle_validator import CandleValidator
from app.market_data.enums import CandleValidationCode
from app.market_data.interval import (
    InvalidTimeframeError,
    get_interval_start,
    parse_timeframe_to_timedelta,
)
from app.market_data.schemas import CandleDTO


def test_interval_parsing():
    td = parse_timeframe_to_timedelta("15m")
    assert td.total_seconds() == 900
    
    td = parse_timeframe_to_timedelta("1h")
    assert td.total_seconds() == 3600
    
    with pytest.raises(InvalidTimeframeError):
        parse_timeframe_to_timedelta("15s")

def test_interval_start():
    dt = datetime(2023, 1, 1, 10, 17, 30, tzinfo=UTC)
    start = get_interval_start(dt, "15m")
    assert start == datetime(2023, 1, 1, 10, 15, 0, tzinfo=UTC)

def test_candle_mapper_rest():
    payload = [
        1672531200000, "16500.5", "16550.0", "16490.0", "16520.1", "100.5",
        1672532099999, "1651000.5", 500, "50.2", "820000.1", "0"
    ]
    candle = CandleMapper.from_binance_rest(payload, "BTCUSDT", "15m")
    
    assert candle.exchange == "binance_testnet"
    assert candle.symbol == "BTCUSDT"
    assert candle.timeframe == "15m"
    assert candle.open == Decimal("16500.5")
    assert candle.close == Decimal("16520.1")
    assert candle.is_closed is True
    assert candle.source == "binance_rest"

def test_candle_mapper_ws():
    payload = {
        "e": "kline",
        "E": 1672532100000,
        "s": "BTCUSDT",
        "k": {
            "t": 1672531200000,
            "T": 1672532099999,
            "s": "BTCUSDT",
            "i": "15m",
            "f": 100,
            "L": 200,
            "o": "16500.5",
            "c": "16520.1",
            "h": "16550.0",
            "l": "16490.0",
            "v": "100.5",
            "n": 500,
            "x": True,
            "q": "1651000.5",
            "V": "50.2",
            "Q": "820000.1",
            "B": "0"
        }
    }
    candle = CandleMapper.from_binance_ws(payload)
    
    assert candle.exchange == "binance_testnet"
    assert candle.symbol == "BTCUSDT"
    assert candle.timeframe == "15m"
    assert candle.open == Decimal("16500.5")
    assert candle.close == Decimal("16520.1")
    assert candle.is_closed is True
    assert candle.source == "binance_ws"

def test_candle_validator_valid():
    validator = CandleValidator(
        allowed_exchanges=["binance_testnet"],
        allowed_symbols=["BTCUSDT"],
        allowed_timeframes=["15m"]
    )
    
    candle = CandleDTO(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        open_time=datetime(2023, 1, 1, 10, 0, 0, tzinfo=UTC),
        close_time=datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC),
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        volume=Decimal("10"),
        is_closed=True,
        source="binance_ws",
        received_at=datetime.now(UTC)
    )
    
    # Mock current server time slightly after close_time
    current_time = datetime(2023, 1, 1, 10, 15, 5, tzinfo=UTC)
    result = validator.validate(candle, current_server_time=current_time)
    
    assert result.is_valid is True
    assert result.code == CandleValidationCode.VALID

def test_candle_validator_invalid_price():
    validator = CandleValidator(["binance_testnet"], ["BTCUSDT"], ["15m"])
    
    candle = CandleDTO(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        open_time=datetime(2023, 1, 1, 10, 0, 0, tzinfo=UTC),
        close_time=datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC),
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("120"), # Low is higher than open/close -> mismatch
        close=Decimal("105"),
        volume=Decimal("10"),
        is_closed=True,
        source="binance_ws",
        received_at=datetime.now(UTC)
    )
    
    current_time = datetime(2023, 1, 1, 10, 15, 5, tzinfo=UTC)
    result = validator.validate(candle, current_server_time=current_time)
    
    assert result.is_valid is False
    assert result.code == CandleValidationCode.PRICE_MISMATCH

def test_candle_validator_zero_volume() -> None:
    validator = CandleValidator(["binance_testnet"], ["BTCUSDT"], ["15m"])
    
    candle = CandleDTO(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        open_time=datetime(2023, 1, 1, 10, 0, 0, tzinfo=UTC),
        close_time=datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC),
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        volume=Decimal("0"),
        quote_volume=Decimal("0"),
        trade_count=0,
        taker_buy_base_volume=Decimal("0"),
        taker_buy_quote_volume=Decimal("0"),
        is_closed=True,
        source="binance_ws",
        received_at=datetime.now(UTC)
    )
    current_time = datetime(2023, 1, 1, 10, 15, 5, tzinfo=UTC)
    result = validator.validate(candle, current_server_time=current_time)
    assert result.is_valid is True

def test_candle_validator_negative_volume() -> None:
    validator = CandleValidator(["binance_testnet"], ["BTCUSDT"], ["15m"])
    
    candle = CandleDTO(
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        open_time=datetime(2023, 1, 1, 10, 0, 0, tzinfo=UTC),
        close_time=datetime(2023, 1, 1, 10, 14, 59, 999000, tzinfo=UTC),
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        volume=Decimal("-1"),
        is_closed=True,
        source="binance_ws",
        received_at=datetime.now(UTC)
    )
    current_time = datetime(2023, 1, 1, 10, 15, 5, tzinfo=UTC)
    result = validator.validate(candle, current_server_time=current_time)
    assert result.is_valid is False
    assert result.code == CandleValidationCode.INVALID_VOLUME
