from collections.abc import Sequence
from decimal import Decimal


class RSI:
    def __init__(self, period: int = 14):
        self.period = period
        self.zero = Decimal("0")
        self.one_hundred = Decimal("100")
        
    def calculate(self, closes: Sequence[Decimal]) -> Decimal | None:
        if not closes or len(closes) < self.period + 1:
            return None
            
        gains = []
        losses = []
        
        for i in range(1, self.period + 1):
            diff = closes[i] - closes[i - 1]
            if diff > self.zero:
                gains.append(diff)
                losses.append(self.zero)
            else:
                gains.append(self.zero)
                losses.append(abs(diff))
                
        avg_gain = sum(gains) / Decimal(str(self.period))
        avg_loss = sum(losses) / Decimal(str(self.period))
        
        p = Decimal(str(self.period))
        for i in range(self.period + 1, len(closes)):
            diff = closes[i] - closes[i - 1]
            current_gain = diff if diff > self.zero else self.zero
            current_loss = abs(diff) if diff < self.zero else self.zero
            
            avg_gain = ((avg_gain * (p - 1)) + current_gain) / p
            avg_loss = ((avg_loss * (p - 1)) + current_loss) / p
            
        if avg_loss == self.zero:
            if avg_gain > self.zero:
                return self.one_hundred
            else:
                return Decimal("50")
                
        rs = avg_gain / avg_loss
        rsi = self.one_hundred - (self.one_hundred / (Decimal("1") + rs))
        return rsi
