"""
Dashboard read, SSE streaming, backtesting, and guarded operator control API endpoints.

Dispatches through `TradingControlBackend`:
- `APP_DEMO_MODE=true`  -> `DemoControlBackend` (zero-config Paper Simulation Engine)
- `APP_DEMO_MODE=false` -> `PostgresControlBackend` (real PostgreSQL persistence)

When `APP_DEMO_MODE=false`, mutating controls strictly enforce server-side scoped RBAC
via `authenticate_operator()` — client-supplied `X-Operator-Roles` headers can never
escalate privileges.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.auth import OperatorContext, authenticate_operator
from app.backtest.engine import BacktestEngine, BacktestRequest
from app.config.settings import settings
from app.market_data.public_feed import PublicFeedError
from app.services.control_service import TradingControlBackend, get_control_backend
from app.strategy.registry import strategy_registry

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
    while enforcing strict server-side scoped API-key RBAC when APP_DEMO_MODE=false.
    """
    if settings.app_demo_mode:
        op_id = (x_operator_id or "demo-operator").strip() or "demo-operator"
        roles = (
            [r.strip() for r in x_operator_roles.split(",") if r.strip()]
            if x_operator_roles
            else ["TRADER", "RISK_MANAGER"]
        )
        return OperatorContext(operator_id=op_id, roles=roles, auth_scope="demo_mode")

    return authenticate_operator(
        api_key=x_api_key,
        operator_id=x_operator_id,
        requested_roles=x_operator_roles,
    )


def _get_backend() -> TradingControlBackend:
    return get_control_backend()


@router.get("/overview")
async def dashboard_overview(
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Return high-level portfolio KPIs, market tickers, bot state, and reconciliation status."""
    return await backend.get_overview()


@router.get("/candles")
async def dashboard_candles(
    symbol: str = Query(default="BTCUSDT", description="Spot pair symbol, e.g. BTCUSDT, ETHUSDT, SOLUSDT"),
    timeframe: str = Query(default="15m", description="Candle interval: 15m, 1h, or 4h"),
    limit: int = Query(default=80, ge=20, le=120),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Return closed OHLCV candles, EMA20/EMA50/RSI14/ATR14 series, strategy signal, and position overlay."""
    try:
        return await backend.get_candles(symbol=symbol, timeframe=timeframe, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/orders")
async def dashboard_orders(
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Return open/closed positions, trade proposals, and execution intents."""
    return await backend.get_orders()


@router.get("/reviews")
async def dashboard_reviews(
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Return AI Trade Reviewer verdicts, fail-closed policy config, and review history."""
    return await backend.get_reviews()


@router.get("/risk")
async def dashboard_risk(
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Return deterministic Risk Policy, live drawdown gauges, circuit breaker, alerts, and audit log."""
    return await backend.get_risk()


@router.get("/strategies")
async def dashboard_strategies() -> dict[str, Any]:
    """Return registered deterministic strategies and configurable default parameters."""
    return {"strategies": strategy_registry.list_strategies()}


@router.post("/backtest")
async def dashboard_run_backtest(
    payload: BacktestRequest,
) -> dict[str, Any]:
    """
    Execute a deterministic historical backtest reusing production IndicatorEngine,
    StrategyRegistry, and RiskEngine over synthetic or read-only public Binance klines.
    """
    engine = BacktestEngine(settings=settings)
    try:
        result = await engine.run(payload)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except PublicFeedError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return result.model_dump(mode="json")


@router.get("/stream")
async def dashboard_stream(
    request: Request,
    interval_seconds: float = Query(default=3.0, ge=0.2, le=30.0),
    max_events: int | None = Query(default=None, ge=1, le=100),
    backend: TradingControlBackend = Depends(_get_backend),
) -> StreamingResponse:
    """
    Server-Sent Events (SSE) stream pushing dashboard overview telemetry updates.

    Monitors client disconnects and cancellation cleanly so Uvicorn shuts down immediately.
    """

    async def _event_generator() -> AsyncGenerator[str, None]:
        emitted = 0
        try:
            while True:
                if await request.is_disconnected():
                    break
                overview = await backend.get_overview()
                data = json.dumps(overview, default=str)
                emitted += 1
                yield f"id: {emitted}\nevent: overview\ndata: {data}\n\n"
                if max_events is not None and emitted >= max_events:
                    break
                # Sleep in short slices so disconnects / server shutdown cancel promptly
                remaining = interval_seconds
                while remaining > 0:
                    if await request.is_disconnected():
                        return
                    step = min(0.25, remaining)
                    await asyncio.sleep(step)
                    remaining -= step
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/market/sync-public")
async def dashboard_sync_public_prices(
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """
    Optional read-only synchronization of live public Binance spot prices into Paper Mode.

    Strictly read-only (`/api/v3/ticker/price`, zero API keys); `LIVE_TRADING_ENABLED` stays false.
    """
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    if not settings.app_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Paper public-price sync is only available when APP_DEMO_MODE=true",
        )
    try:
        return await backend.sync_public_market_prices(operator_id=operator.operator_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/controls/pause")
async def control_pause(
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Pause signal execution and new order validation."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        bot_status = await backend.pause_bot(reason=payload.reason, operator_id=operator.operator_id)
        return {"status": "paused", "bot_status": bot_status}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/controls/resume")
async def control_resume(
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Resume paused trading pipeline."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        bot_status = await backend.resume_bot(reason=payload.reason, operator_id=operator.operator_id)
        return {"status": "resumed", "bot_status": bot_status}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/controls/kill-switch/activate")
async def control_activate_kill_switch(
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Engage the persistent Kill Switch, halting all new trade approvals and execution intents."""
    if "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="RISK_MANAGER role required")
    bot_status = await backend.activate_kill_switch(reason=payload.reason, operator_id=operator.operator_id)
    return {"status": "kill_switch_active", "bot_status": bot_status}


@router.post("/controls/kill-switch/reset")
async def control_reset_kill_switch(
    payload: KillSwitchResetPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Reset the persistent Kill Switch with mandatory explicit confirmation phrase."""
    if "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="RISK_MANAGER role required")
    try:
        bot_status = await backend.reset_kill_switch(
            reason=payload.reason,
            confirmation=payload.confirmation,
            operator_id=operator.operator_id,
        )
        return {"status": "kill_switch_reset", "bot_status": bot_status}
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/approve")
async def control_approve_proposal(
    proposal_id: str,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Approve a pending trade proposal after fresh deterministic Risk Engine re-validation."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        return await backend.approve_proposal(proposal_id=proposal_id, operator_id=operator.operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/reject")
async def control_reject_proposal(
    proposal_id: str,
    payload: ReasonPayload,
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Reject a pending trade proposal and record the operator decision in the audit log."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    try:
        return await backend.reject_proposal(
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
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Advance simulated closed candles and re-run Indicator -> Strategy -> AI Review -> Risk checks."""
    if not settings.app_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Simulation ticks are only available when APP_DEMO_MODE=true",
        )
    try:
        return await backend.step_market(steps=payload.steps, focus_symbol=payload.symbol)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/simulate/reset")
async def control_simulate_reset(
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Reset paper simulation state back to its clean deterministic baseline."""
    if not settings.app_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Simulation reset is only available when APP_DEMO_MODE=true",
        )
    try:
        overview = await backend.reset_simulation(operator_id=operator.operator_id)
        return {"status": "reset", "overview": overview}
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/reconcile")
async def control_reconcile(
    operator: OperatorContext = Depends(_resolve_dashboard_operator),
    backend: TradingControlBackend = Depends(_get_backend),
) -> dict[str, Any]:
    """Execute read-only balance and order reconciliation check."""
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    return await backend.run_reconciliation(operator_id=operator.operator_id)
