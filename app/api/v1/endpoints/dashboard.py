"""
Dashboard read & guarded operator control API endpoints.

In Demo / Paper Simulation Mode (APP_DEMO_MODE=true, default), all telemetry
and actions execute safely against the in-memory DemoSimulationEngine with zero
live exchange calls. When APP_DEMO_MODE=false, mutating controls strictly
enforce operator API-key and role headers.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.auth import OperatorContext
from app.config.settings import settings
from app.demo.simulator import DemoSimulationEngine, get_demo_engine

router = APIRouter(tags=["dashboard"])


class ReasonPayload(BaseModel):
    reason: str = Field(default="Operator action via dashboard", min_length=1, max_length=240)


class KillSwitchResetPayload(BaseModel):
    reason: str = Field(default="Operator manual reset after review", min_length=1, max_length=240)
    confirmation: str = Field(..., min_length=1, max_length=64)


class SimulationTickPayload(BaseModel):
    steps: int = Field(default=1, ge=1, le=10)
    symbol: str | None = Field(default=None)


def _resolve_dashboard_operator(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    x_operator_id: str | None = Header(default=None, alias="X-Operator-Id"),
    x_operator_roles: str | None = Header(default=None, alias="X-Operator-Roles"),
) -> OperatorContext:
    """
    Allows frictionless local paper-demo control when APP_DEMO_MODE=true,
    while enforcing strict API-key + role auth when APP_DEMO_MODE=false.
    """
    if settings.app_demo_mode:
        op_id = (x_operator_id or "demo-operator").strip() or "demo-operator"
        roles = (
            [r.strip() for r in x_operator_roles.split(",") if r.strip()]
            if x_operator_roles
            else ["TRADER", "RISK_MANAGER"]
        )
        return OperatorContext(operator_id=op_id, roles=roles)

    if not x_api_key or not hmac.compare_digest(x_api_key, settings.secret_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header",
        )
    if not x_operator_id or not x_operator_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Operator-Id header",
        )
    roles = [r.strip() for r in (x_operator_roles or "").split(",") if r.strip()]
    return OperatorContext(operator_id=x_operator_id.strip(), roles=roles)


def _get_engine() -> DemoSimulationEngine:
    return get_demo_engine()


@router.get("/overview")
async def dashboard_overview(
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Return high-level portfolio KPIs, market tickers, bot state, and reconciliation status."""
    return engine.get_overview()


@router.get("/candles")
async def dashboard_candles(
    symbol: str = Query(default="BTCUSDT", description="Spot pair symbol, e.g. BTCUSDT, ETHUSDT, SOLUSDT"),
    timeframe: str = Query(default="15m", description="Candle interval: 15m, 1h, or 4h"),
    limit: int = Query(default=80, ge=20, le=120),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Return closed OHLCV candles, EMA20/EMA50/RSI14/ATR14 series, strategy signal, and position overlay."""
    try:
        return engine.get_candles(symbol=symbol, timeframe=timeframe, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/orders")
async def dashboard_orders(
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Return simulated open/closed positions, trade proposals, and execution intents."""
    return engine.get_orders()


@router.get("/reviews")
async def dashboard_reviews(
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Return AI Trade Reviewer verdicts, fail-closed policy config, and review history."""
    return engine.get_reviews()


@router.get("/risk")
async def dashboard_risk(
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Return deterministic Risk Policy, live drawdown gauges, circuit breaker, alerts, and audit log."""
    return engine.get_risk()


@router.post("/controls/pause")
async def control_pause(
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Pause signal execution and new order validation."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        bot_status = await engine.pause_bot(reason=payload.reason, operator_id=operator.operator_id)
        return {"status": "paused", "bot_status": bot_status}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/controls/resume")
async def control_resume(
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Resume paused paper trading pipeline."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        bot_status = await engine.resume_bot(reason=payload.reason, operator_id=operator.operator_id)
        return {"status": "resumed", "bot_status": bot_status}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/controls/kill-switch/activate")
async def control_activate_kill_switch(
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Engage the persistent Kill Switch, halting all new trade approvals and execution intents."""
    if "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="RISK_MANAGER role required")
    bot_status = await engine.activate_kill_switch(reason=payload.reason, operator_id=operator.operator_id)
    return {"status": "kill_switch_active", "bot_status": bot_status}


@router.post("/controls/kill-switch/reset")
async def control_reset_kill_switch(
    payload: KillSwitchResetPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Reset the persistent Kill Switch with mandatory explicit confirmation phrase."""
    if "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="RISK_MANAGER role required")
    try:
        bot_status = await engine.reset_kill_switch(
            reason=payload.reason,
            confirmation=payload.confirmation,
            operator_id=operator.operator_id,
        )
        return {"status": "kill_switch_reset", "bot_status": bot_status}
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/approve")
async def control_approve_proposal(
    proposal_id: str,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Approve a pending trade proposal after fresh deterministic Risk Engine re-validation."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        return await engine.approve_proposal(proposal_id=proposal_id, operator_id=operator.operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/reject")
async def control_reject_proposal(
    proposal_id: str,
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Reject a pending trade proposal and record the operator decision in the audit log."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        return await engine.reject_proposal(
            proposal_id=proposal_id,
            reason=payload.reason,
            operator_id=operator.operator_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/simulate/tick")
async def control_simulate_tick(
    payload: SimulationTickPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Advance simulated closed candles and re-run Indicator -> Strategy -> AI Review -> Risk checks."""
    if not settings.app_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Simulation ticks are only available when APP_DEMO_MODE=true",
        )
    return await engine.step_market(steps=payload.steps, focus_symbol=payload.symbol)


@router.post("/simulate/reset")
async def control_simulate_reset(
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Reset paper simulation state back to its clean deterministic baseline."""
    if not settings.app_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Simulation reset is only available when APP_DEMO_MODE=true",
        )
    overview = await engine.reset(operator_id=operator.operator_id)
    return {"status": "reset", "overview": overview}


@router.post("/reconcile")
async def control_reconcile(
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    engine: DemoSimulationEngine = Depends(_get_engine),
) -> dict[str, Any]:
    """Execute read-only balance and order reconciliation check."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    return await engine.run_reconciliation(operator_id=operator.operator_id)
