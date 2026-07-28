from unittest.mock import patch

import pytest

from app.execution.clock import ExchangeClock


def test_exchange_clock_initial_state():
    clock = ExchangeClock(stale_after_seconds=10)
    assert clock.sample_count == 0
    assert clock.is_stale() is True

def test_exchange_clock_sync():
    clock = ExchangeClock()
    
    # RTT is 100ms. request=1000, receive=1100. Midpoint local=1050
    # Server time at midpoint = 2050
    # Offset = server - local = 2050 - 1050 = 1000
    
    clock.record_sync(
        request_time_ms=1000,
        receive_time_ms=1100,
        server_time_ms=2050
    )
    
    assert clock.sample_count == 1
    assert clock.is_stale() is False
    assert clock.offset_ms == 1000
    
    # get_server_time_ms with local_time
    assert clock.get_server_time_ms(3000) == 4000

def test_exchange_clock_stale():
    clock = ExchangeClock(stale_after_seconds=5.0)
    
    with patch("time.monotonic", return_value=100.0):
        clock.record_sync(1000, 1100, 2050)
        assert clock.is_stale() is False
        
    with patch("time.monotonic", return_value=104.9):
        assert clock.is_stale() is False
        
    with patch("time.monotonic", return_value=105.1):
        assert clock.is_stale() is True
        
        with pytest.raises(ValueError, match="Exchange clock is stale or unsynchronized"):
            clock.get_server_time_ms(3000)

def test_exchange_clock_negative_rtt():
    clock = ExchangeClock()
    
    # For some reason, receive < request
    clock.record_sync(
        request_time_ms=1100,
        receive_time_ms=1000,
        server_time_ms=2050
    )
    
    assert clock.sample_count == 0
    assert clock.is_stale() is True
