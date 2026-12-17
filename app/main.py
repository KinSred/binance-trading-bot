"""FastAPI entrypoint serving the Web Control Dashboard, Dashboard API, and Admin API."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.v1.endpoints import admin, dashboard
from app.config.settings import settings
from app.demo.simulator import get_demo_engine

WEB_DIR = Path(__file__).resolve().parent / "web"
STATIC_DIR = WEB_DIR / "static"


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Safety-first algorithmic trading bot & monitoring terminal for Binance Spot. "
            "Includes deterministic EMA/RSI/ATR strategy engine, hard risk guardrails, "
            "fail-closed AI trade review, human-in-the-loop proposal approvals, and "
            "zero-config Paper Simulation Mode."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
    )

    @application.middleware("http")
    async def add_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    application.include_router(dashboard.router, prefix="/api/v1/dashboard")
    application.include_router(admin.router, prefix="/api/v1/admin", tags=["admin"])

    @application.get("/health", tags=["system"])
    @application.get("/api/v1/health", tags=["system"])
    async def health_check() -> dict[str, Any]:
        engine = get_demo_engine()
        overview = engine.get_overview()
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": __version__,
            "mode": overview["mode"],
            "demo_mode": settings.app_demo_mode,
            "execution_mode": settings.execution_mode,
            "live_trading_enabled": settings.live_trading_enabled,
            "human_approval_required": settings.human_approval_required,
            "bot_paused": overview["bot_status"]["paused"],
            "kill_switch_active": overview["bot_status"]["kill_switch_active"],
            "timestamp": datetime.now(UTC).isoformat(),
        }

    @application.get("/", include_in_schema=False, response_model=None)
    @application.get("/dashboard", include_in_schema=False, response_model=None)
    async def serve_dashboard() -> Response:
        index_path = WEB_DIR / "index.html"
        if not index_path.exists():
            return HTMLResponse(
                "<h1>Binance Algorithmic Trading Bot</h1><p>Dashboard assets not found.</p>",
                status_code=503,
            )
        return FileResponse(str(index_path), media_type="text/html; charset=utf-8")

    return application


app = create_app()
