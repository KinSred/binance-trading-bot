import logging
import time

logger = logging.getLogger(__name__)

class ExchangeClock:
    """
    Tracks the time offset between local machine and exchange servers
    using midpoint round-trip time calculation.
    """
    def __init__(self, stale_after_seconds: float = 3600.0):
        self.stale_after_seconds = stale_after_seconds
        
        self.offset_ms: int = 0
        self.synchronized_at_monotonic: float = 0.0
        self.sample_count: int = 0
        
    def record_sync(self, request_time_ms: int, receive_time_ms: int, server_time_ms: int) -> None:
        """
        Record a synchronization event with the server.
        Calculates the midpoint RTT and updates the offset.
        """
        rtt_ms = receive_time_ms - request_time_ms
        if rtt_ms < 0:
            logger.warning(f"Negative RTT ({rtt_ms}ms) detected, ignoring sync")
            return
            
        # Estimate that the server received the request at exactly halfway through the RTT
        estimated_local_time_at_server_processing = request_time_ms + (rtt_ms // 2)
        
        # Offset is how much we need to add to our local time to get server time
        new_offset = server_time_ms - estimated_local_time_at_server_processing
        
        # We could use exponential moving average, but for now simple replacement is often enough
        self.offset_ms = new_offset
        self.synchronized_at_monotonic = time.monotonic()
        self.sample_count += 1
        
        logger.debug(f"Exchange clock synced. RTT={rtt_ms}ms, offset={self.offset_ms}ms, samples={self.sample_count}")
        
    def is_stale(self) -> bool:
        """Return True if the clock synchronization is considered stale or missing."""
        if self.sample_count == 0:
            return True
            
        elapsed = time.monotonic() - self.synchronized_at_monotonic
        return elapsed > self.stale_after_seconds
        
    def get_server_time_ms(self, local_time_ms: int | None = None) -> int:
        """
        Get the estimated server time for a given local time (or now).
        Raises ValueError if the clock is stale.
        """
        if self.is_stale():
            raise ValueError("Exchange clock is stale or unsynchronized")
            
        if local_time_ms is None:
            local_time_ms = int(time.time() * 1000)
            
        return local_time_ms + self.offset_ms
