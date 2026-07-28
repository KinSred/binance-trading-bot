from collections.abc import Sequence
from decimal import Decimal


class EMA:
    def __init__(self, period: int):
        self.period = period
        self.alpha = Decimal("2") / Decimal(str(period + 1))
        
    def calculate(self, closes: Sequence[Decimal]) -> Decimal | None:
        if not closes or len(closes) < self.period:
            return None
            
        seed_closes = closes[:self.period]
        sma = sum(seed_closes) / Decimal(str(self.period))
        
        current_ema = sma
        for close in closes[self.period:]:
            current_ema = (close - current_ema) * self.alpha + current_ema
            
        return current_ema
