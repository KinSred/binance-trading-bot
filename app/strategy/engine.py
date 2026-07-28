import hashlib
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.models.market import MarketSnapshot
from app.strategy.schemas import CandidateAction, PositionContext, StrategyCandidateDTO


class StrategyEngine:
    VERSION = "1.0.0"
    
    def __init__(self, stale_tolerance_seconds: int = 300):
        self.stale_tolerance_seconds = stale_tolerance_seconds
        
    @property
    def config_hash(self) -> str:
        """Hash of the configuration used for strategy generation."""
        config = {
            "version": self.VERSION,
            "stale_tolerance_seconds": self.stale_tolerance_seconds,
            "rules": {
                "ema_trend": "ema20 > ema50",
                "price_trend": "close > ema20",
                "rsi_range": "50 <= rsi14 <= 68",
                "volume_surge": "volume >= volume_sma20"
            }
        }
        return hashlib.sha256(json.dumps(config, sort_keys=True).encode("utf-8")).hexdigest()

    def evaluate(
        self, 
        snapshot: MarketSnapshot, 
        position: PositionContext, 
        evaluation_time: datetime,
        supersedes_candidate_id: uuid.UUID | None = None
    ) -> StrategyCandidateDTO:
        
        reasons = []
        
        # 1. Freshness Check
        latency = (evaluation_time - snapshot.candle_close_time).total_seconds()
        if latency > self.stale_tolerance_seconds:
            reasons.append(f"Snapshot is stale. Latency: {latency}s")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)
            
        # 2. Warmup Check
        if not snapshot.warmup_complete:
            reasons.append("Indicators warmup not complete")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)
            
        # 3. Gap Check
        if "DATA_GAP_UNRESOLVED" in snapshot.data_quality_flags:
            reasons.append("Unresolved data gap")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

        # 4. Exit Rules
        if position.is_open:
            if snapshot.ema20 is not None and snapshot.close < snapshot.ema20:
                reasons.append(f"Price {snapshot.close} crossed below EMA20 {snapshot.ema20}")
                return self._build_dto(snapshot, CandidateAction.EXIT, 1.0, reasons, supersedes_candidate_id)
            
            reasons.append("Position open, exit conditions not met")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)
            
        # 5. Entry Rules (ENTER_LONG)
        if snapshot.ema20 is None or snapshot.ema50 is None or snapshot.rsi14 is None or snapshot.volume_sma20 is None:
            reasons.append("Missing indicator values despite warmup complete")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)
            
        trend_up = snapshot.ema20 > snapshot.ema50
        price_above = snapshot.close > snapshot.ema20
        rsi_valid = Decimal("50") <= snapshot.rsi14 <= Decimal("68")
        volume_surge = snapshot.volume >= snapshot.volume_sma20
        
        if trend_up and price_above and rsi_valid and volume_surge:
            reasons.append("All entry conditions met")
            return self._build_dto(snapshot, CandidateAction.ENTER_LONG, 1.0, reasons, supersedes_candidate_id)
            
        if not trend_up:
            reasons.append("EMA20 not above EMA50")
        if not price_above:
            reasons.append("Price not above EMA20")
        if not rsi_valid:
            reasons.append(f"RSI {snapshot.rsi14} outside [50, 68]")
        if not volume_surge:
            reasons.append("Volume below SMA20")
            
        return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

    def _build_dto(
        self, 
        snapshot: MarketSnapshot, 
        action: CandidateAction, 
        confidence: float, 
        reasons: list[str],
        supersedes_candidate_id: uuid.UUID | None
    ) -> StrategyCandidateDTO:
        return StrategyCandidateDTO(
            id=uuid.uuid4(),
            market_snapshot_id=snapshot.id,
            strategy_version=self.VERSION,
            strategy_config_hash=self.config_hash,
            input_hash=snapshot.input_hash,
            supersedes_candidate_id=supersedes_candidate_id,
            action=action,
            confidence=confidence,
            reasons=reasons,
            created_at=datetime.now(UTC)
        )
