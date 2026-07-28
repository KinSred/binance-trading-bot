import re
from datetime import datetime, timedelta


class InvalidTimeframeError(ValueError):
    pass

def parse_timeframe_to_timedelta(timeframe: str) -> timedelta:
    match = re.match(r"^(\d+)([mhd])$", timeframe)
    if not match:
        raise InvalidTimeframeError(f"Unsupported timeframe format: {timeframe}")
    
    value = int(match.group(1))
    unit = match.group(2)
    
    if unit == 'm':
        return timedelta(minutes=value)
    elif unit == 'h':
        return timedelta(hours=value)
    elif unit == 'd':
        return timedelta(days=value)
    raise InvalidTimeframeError(f"Unsupported timeframe unit: {unit}")

def get_expected_next_candle_open(current_close_time: datetime, timeframe: str) -> datetime:
    """
    Given a candle's close time (which falls right at the boundary minus 1 millisecond),
    return the exact boundary of the next candle open time.
    Binance has open_time exactly on boundary (e.g. 10:00:00.000) and close_time at boundary + timeframe - 1ms.
    """
    if current_close_time.tzinfo is None:
        raise ValueError("Timezone must be aware (UTC)")
        
    return current_close_time + timedelta(milliseconds=1)

def get_expected_next_candle_close(current_close_time: datetime, timeframe: str) -> datetime:
    """
    Return the close time of the next candle.
    """
    if current_close_time.tzinfo is None:
        raise ValueError("Timezone must be aware (UTC)")
        
    delta = parse_timeframe_to_timedelta(timeframe)
    return current_close_time + delta

def get_interval_start(dt: datetime, timeframe: str) -> datetime:
    """
    Align a datetime to the start of the timeframe boundary.
    For example, 10:17:00 with 15m becomes 10:15:00.
    """
    if dt.tzinfo is None:
        raise ValueError("Timezone must be aware (UTC)")
        
    match = re.match(r"^(\d+)([mhd])$", timeframe)
    if not match:
        raise InvalidTimeframeError(f"Unsupported timeframe format: {timeframe}")
        
    value = int(match.group(1))
    unit = match.group(2)
    
    dt = dt.replace(second=0, microsecond=0)
    
    if unit == 'm':
        aligned_minute = (dt.minute // value) * value
        return dt.replace(minute=aligned_minute)
    elif unit == 'h':
        aligned_hour = (dt.hour // value) * value
        return dt.replace(hour=aligned_hour, minute=0)
    elif unit == 'd':
        return dt.replace(hour=0, minute=0)
        
    raise InvalidTimeframeError(f"Unsupported timeframe unit: {unit}")
