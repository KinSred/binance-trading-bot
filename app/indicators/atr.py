from collections.abc import Sequence
from decimal import Decimal


class ATR:
    def __init__(self, period: int = 14):
        self.period = period
        
    def calculate(self, highs: Sequence[Decimal], lows: Sequence[Decimal], closes: Sequence[Decimal]) -> Decimal | None:
        if not highs or len(highs) < self.period + 1:
            return None
            
        true_ranges = []
        
        for i in range(1, self.period + 1):
            tr1 = highs[i] - lows[i]
            tr2 = abs(highs[i] - closes[i - 1])
            tr3 = abs(lows[i] - closes[i - 1])
            true_ranges.append(max(tr1, tr2, tr3))
            
        avg_tr = sum(true_ranges) / Decimal(str(self.period))
        
        p = Decimal(str(self.period))
        for i in range(self.period + 1, len(closes)):
            tr1 = highs[i] - lows[i]
            tr2 = abs(highs[i] - closes[i - 1])
            tr3 = abs(lows[i] - closes[i - 1])
            current_tr = max(tr1, tr2, tr3)
            
            avg_tr = ((avg_tr * (p - 1)) + current_tr) / p
            
        return avg_tr
