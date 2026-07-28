from datetime import UTC, datetime
from decimal import Decimal

from app.market_data.enums import CandleValidationCode
from app.market_data.interval import parse_timeframe_to_timedelta
from app.market_data.schemas import CandleDTO, ValidationResult


class CandleValidator:
    def __init__(
        self,
        allowed_exchanges: list[str],
        allowed_symbols: list[str],
        allowed_timeframes: list[str],
        stale_after_seconds: int = 300,
        future_tolerance_seconds: int = 60,
    ):
        self.allowed_exchanges = allowed_exchanges
        self.allowed_symbols = allowed_symbols
        self.allowed_timeframes = allowed_timeframes
        self.stale_after_seconds = stale_after_seconds
        self.future_tolerance_seconds = future_tolerance_seconds

    def validate(
        self, candle: CandleDTO, current_server_time: datetime | None = None
    ) -> ValidationResult:
        warnings = []

        if current_server_time is None:
            current_server_time = datetime.now(UTC)

        if candle.exchange not in self.allowed_exchanges:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_EXCHANGE)

        if candle.symbol not in self.allowed_symbols:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_SYMBOL)

        if candle.timeframe not in self.allowed_timeframes:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_TIMEFRAME)

        if candle.open_time.tzinfo is None or candle.close_time.tzinfo is None:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_TIMESTAMP)

        if candle.close_time <= candle.open_time:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_DURATION)

        try:
            expected_delta = parse_timeframe_to_timedelta(candle.timeframe)
        except ValueError:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_TIMEFRAME)

        actual_delta = candle.close_time - candle.open_time

        # Binance specific: close_time is exactly expected_delta - 1 millisecond
        # We allow a small tolerance in case of rounding, e.g. up to 1 second
        expected_duration_seconds = expected_delta.total_seconds()
        actual_duration_seconds = actual_delta.total_seconds()

        if abs(actual_duration_seconds - expected_duration_seconds) > 1.0:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_DURATION)

        zero = Decimal("0")
        if candle.open <= zero or candle.high <= zero or candle.low <= zero or candle.close <= zero:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_PRICE)

        if candle.volume < zero:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_VOLUME)

        if candle.quote_volume is not None and candle.quote_volume < zero:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_VOLUME)

        if candle.taker_buy_base_volume is not None and candle.taker_buy_base_volume < zero:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_VOLUME)

        if candle.taker_buy_quote_volume is not None and candle.taker_buy_quote_volume < zero:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_VOLUME)

        if candle.trade_count is not None and candle.trade_count < 0:
            return ValidationResult(is_valid=False, code=CandleValidationCode.INVALID_VOLUME)

        if candle.high < candle.open or candle.high < candle.close or candle.high < candle.low:
            return ValidationResult(is_valid=False, code=CandleValidationCode.PRICE_MISMATCH)

        if candle.low > candle.open or candle.low > candle.close:
            return ValidationResult(is_valid=False, code=CandleValidationCode.PRICE_MISMATCH)

        if not candle.is_closed:
            return ValidationResult(is_valid=False, code=CandleValidationCode.NOT_CLOSED)

        # Future candle check
        time_difference = (candle.close_time - current_server_time).total_seconds()
        if time_difference > self.future_tolerance_seconds:
            return ValidationResult(is_valid=False, code=CandleValidationCode.FUTURE_CANDLE)

        # Stale data check (only for realtime WS, not backfill)
        if candle.source == "binance_ws":
            stale_difference = (current_server_time - candle.close_time).total_seconds()
            if stale_difference > self.stale_after_seconds:
                warnings.append(f"Stale data warning: {(stale_difference)}s old")
                return ValidationResult(
                    is_valid=False, code=CandleValidationCode.STALE_DATA, warnings=warnings
                )

        return ValidationResult(
            is_valid=True, code=CandleValidationCode.VALID, warnings=warnings, candle=candle
        )
