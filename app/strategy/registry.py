"""Configurable strategy plugin registry wrapping deterministic strategy rules."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from pydantic import BaseModel, Field, model_validator

from app.models.market import MarketSnapshot
from app.strategy.engine import StrategyEngine
from app.strategy.schemas import CandidateAction, PositionContext, StrategyCandidateDTO


class StrategyParams(BaseModel):
    """Configurable parameters for trend-following strategies."""

    ema_fast: int = Field(default=20, ge=2, le=100)
    ema_slow: int = Field(default=50, ge=5, le=250)
    rsi_min: Decimal = Field(default=Decimal("50"), ge=Decimal("1"), le=Decimal("99"))
    rsi_max: Decimal = Field(default=Decimal("68"), ge=Decimal("1"), le=Decimal("99"))
    stop_atr_mult: Decimal = Field(default=Decimal("1.5"), gt=Decimal("0"), le=Decimal("10"))
    target_rr: Decimal = Field(default=Decimal("2.0"), gt=Decimal("0.5"), le=Decimal("10"))
    stale_tolerance_seconds: int = Field(default=300, ge=1)

    @model_validator(mode="after")
    def validate_bounds(self) -> StrategyParams:
        if self.ema_fast >= self.ema_slow:
            raise ValueError("ema_fast must be strictly less than ema_slow")
        if self.rsi_min >= self.rsi_max:
            raise ValueError("rsi_min must be strictly less than rsi_max")
        return self


class BaseStrategy(Protocol):
    """Protocol implemented by all registered deterministic strategies."""

    name: str
    version: str
    params: StrategyParams

    @property
    def config_hash(self) -> str: ...

    def evaluate(
        self,
        snapshot: MarketSnapshot,
        position: PositionContext,
        evaluation_time: datetime,
        supersedes_candidate_id: uuid.UUID | None = None,
    ) -> StrategyCandidateDTO: ...


class EmaRsiTrendStrategy:
    """
    Default deterministic spot trend-following strategy.

    When instantiated with default `StrategyParams` (EMA 20/50, RSI [50, 68],
    1.5x ATR stop, 2.0 R:R), delegates directly to `StrategyEngine` so
    evaluation outputs and hashes stay 100% deterministic and identical.
    """

    name = "ema_rsi_trend"
    version = StrategyEngine.VERSION

    def __init__(self, params: StrategyParams | None = None) -> None:
        self.params = params or StrategyParams()
        self._default_engine = StrategyEngine(stale_tolerance_seconds=self.params.stale_tolerance_seconds)

    def _is_default_rules(self) -> bool:
        return (
            self.params.ema_fast == 20
            and self.params.ema_slow == 50
            and self.params.rsi_min == Decimal("50")
            and self.params.rsi_max == Decimal("68")
        )

    @property
    def config_hash(self) -> str:
        if self._is_default_rules():
            return self._default_engine.config_hash
        config = {
            "name": self.name,
            "version": self.version,
            "stale_tolerance_seconds": self.params.stale_tolerance_seconds,
            "ema_fast": self.params.ema_fast,
            "ema_slow": self.params.ema_slow,
            "rsi_min": str(self.params.rsi_min),
            "rsi_max": str(self.params.rsi_max),
            "stop_atr_mult": str(self.params.stop_atr_mult),
            "target_rr": str(self.params.target_rr),
        }
        return hashlib.sha256(json.dumps(config, sort_keys=True).encode("utf-8")).hexdigest()

    def evaluate(
        self,
        snapshot: MarketSnapshot,
        position: PositionContext,
        evaluation_time: datetime,
        supersedes_candidate_id: uuid.UUID | None = None,
    ) -> StrategyCandidateDTO:
        if self._is_default_rules():
            return self._default_engine.evaluate(
                snapshot=snapshot,
                position=position,
                evaluation_time=evaluation_time,
                supersedes_candidate_id=supersedes_candidate_id,
            )

        reasons: list[str] = []
        latency = (evaluation_time - snapshot.candle_close_time).total_seconds()
        if latency > self.params.stale_tolerance_seconds:
            reasons.append(f"Snapshot is stale. Latency: {latency}s")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

        if not snapshot.warmup_complete:
            reasons.append("Indicators warmup not complete")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

        if "DATA_GAP_UNRESOLVED" in snapshot.data_quality_flags:
            reasons.append("Unresolved data gap")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

        ema_fast_val = snapshot.ema20
        ema_slow_val = snapshot.ema50

        if position.is_open:
            if ema_fast_val is not None and snapshot.close < ema_fast_val:
                reasons.append(
                    f"Price {snapshot.close} crossed below EMA{self.params.ema_fast} {ema_fast_val}"
                )
                return self._build_dto(snapshot, CandidateAction.EXIT, 1.0, reasons, supersedes_candidate_id)
            reasons.append("Position open, exit conditions not met")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

        if (
            ema_fast_val is None
            or ema_slow_val is None
            or snapshot.rsi14 is None
            or snapshot.volume_sma20 is None
        ):
            reasons.append("Missing indicator values despite warmup complete")
            return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

        trend_up = ema_fast_val > ema_slow_val
        price_above = snapshot.close > ema_fast_val
        rsi_valid = self.params.rsi_min <= snapshot.rsi14 <= self.params.rsi_max
        volume_surge = snapshot.volume >= snapshot.volume_sma20

        if trend_up and price_above and rsi_valid and volume_surge:
            reasons.append("All entry conditions met")
            return self._build_dto(snapshot, CandidateAction.ENTER_LONG, 1.0, reasons, supersedes_candidate_id)

        if not trend_up:
            reasons.append(f"EMA{self.params.ema_fast} not above EMA{self.params.ema_slow}")
        if not price_above:
            reasons.append(f"Price not above EMA{self.params.ema_fast}")
        if not rsi_valid:
            reasons.append(f"RSI {snapshot.rsi14} outside [{self.params.rsi_min}, {self.params.rsi_max}]")
        if not volume_surge:
            reasons.append("Volume below SMA20")

        return self._build_dto(snapshot, CandidateAction.HOLD, 0.0, reasons, supersedes_candidate_id)

    def _build_dto(
        self,
        snapshot: MarketSnapshot,
        action: CandidateAction,
        confidence: float,
        reasons: list[str],
        supersedes_candidate_id: uuid.UUID | None,
    ) -> StrategyCandidateDTO:
        return StrategyCandidateDTO(
            id=uuid.uuid4(),
            market_snapshot_id=snapshot.id,
            strategy_version=self.version,
            strategy_config_hash=self.config_hash,
            input_hash=snapshot.input_hash,
            supersedes_candidate_id=supersedes_candidate_id,
            action=action,
            confidence=confidence,
            reasons=reasons,
            created_at=datetime.now(UTC),
        )


StrategyFactory = Callable[[StrategyParams | None], BaseStrategy]


class StrategyRegistry:
    """Central registry for pluggable deterministic trading strategies."""

    def __init__(self) -> None:
        self._strategies: dict[str, tuple[StrategyFactory, str]] = {}

    def register(self, name: str, factory: StrategyFactory, description: str = "") -> None:
        key = name.strip().lower()
        if not key:
            raise ValueError("Strategy name must not be empty")
        self._strategies[key] = (factory, description)

    def create(self, name: str = "ema_rsi_trend", params: StrategyParams | None = None) -> BaseStrategy:
        key = name.strip().lower()
        entry = self._strategies.get(key)
        if entry is None:
            available = ", ".join(sorted(self._strategies.keys()))
            raise KeyError(f"Unknown strategy '{name}'. Available strategies: {available}")
        factory, _ = entry
        return factory(params)

    def list_strategies(self) -> list[dict[str, Any]]:
        defaults = StrategyParams()
        return [
            {
                "name": name,
                "description": desc,
                "default_params": {
                    "ema_fast": defaults.ema_fast,
                    "ema_slow": defaults.ema_slow,
                    "rsi_min": float(defaults.rsi_min),
                    "rsi_max": float(defaults.rsi_max),
                    "stop_atr_mult": float(defaults.stop_atr_mult),
                    "target_rr": float(defaults.target_rr),
                },
            }
            for name, (_, desc) in sorted(self._strategies.items())
        ]


def _create_ema_rsi_trend(params: StrategyParams | None = None) -> BaseStrategy:
    return EmaRsiTrendStrategy(params)


def build_default_registry() -> StrategyRegistry:
    registry = StrategyRegistry()
    registry.register(
        "ema_rsi_trend",
        _create_ema_rsi_trend,
        description="Deterministic Spot EMA trend + RSI momentum + volume confirmation with ATR risk sizing",
    )
    return registry


strategy_registry = build_default_registry()
