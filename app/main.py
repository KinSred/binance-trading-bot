"""FastAPI entrypoint serving the Web Control Dashboard, Dashboard API, Admin API, and Prometheus /metrics."""

from __future__ import annotations

import time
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
from app.core.metrics import PROMETHEUS_CONTENT_TYPE, get_prometheus_metrics
from app.services.control_service import get_control_backend

WEB_DIR = Path(__file__).resolve().parent / "web"
STATIC_DIR = WEB_DIR / "static"


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Safety-first algorithmic trading bot & monitoring terminal for Binance Spot. "
            "Includes deterministic EMA/RSI/ATR strategy engine, strategy registry, historical "
            "backtesting engine, hard risk guardrails, fail-closed AI trade review, human-in-the-loop "
            "proposal approvals, SSE telemetry stream, Prometheus metrics, and zero-config paper simulation."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
    )

    @application.middleware("http")
    async def add_security_headers_and_metrics(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")

        metrics = get_prometheus_metrics()
        path = request.url.path
        if path != "/metrics":
            metrics.increment_counter(
                "btb_http_requests_total",
                tags={
                    "method": request.method,
                    "path": path,
                    "status": str(response.status_code),
                },
            )
            metrics.observe_duration(
                "btb_http_request_duration_ms",
                elapsed_ms,
                tags={"method": request.method, "path": path},
            )
        return response

    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    application.include_router(dashboard.router, prefix="/api/v1/dashboard")
    application.include_router(admin.router, prefix="/api/v1/admin", tags=["admin"])

    @application.get("/metrics", tags=["system"], include_in_schema=True)
    async def prometheus_metrics() -> Response:
        """Expose application and trading telemetry in Prometheus text exposition format 0.0.4."""
        body = get_prometheus_metrics().render_prometheus()
        return Response(content=body, media_type=PROMETHEUS_CONTENT_TYPE)

    @application.get("/health", tags=["system"])
    @application.get("/api/v1/health", tags=["system"])
    async def health_check() -> dict[str, Any]:
        backend = get_control_backend()
        overview = await backend.get_overview()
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

    @application.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        svg = (
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
            "<rect width='32' height='32' rx='8' fill='#121823'/>"
            "<path d='M6 22l7-7 5 5 8-9M21 11h5v5' fill='none' stroke='#60a5fa' "
            "stroke-width='2.6' stroke-linecap='round' stroke-linejoin='round'/>"
            "</svg>"
        )
        return Response(
            content=svg,
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=86400"},
        )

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
