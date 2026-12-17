import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app import __version__
from app.config.settings import settings
from app.demo.simulator import get_demo_engine, reset_demo_engine
from app.main import create_app
from app.services.control_service import DemoControlBackend


@pytest.fixture
def client():
    reset_demo_engine()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def test_version_and_health_endpoints(client: TestClient):
    assert __version__ == "1.2.0"

    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["app"] == "EzQuant"
        assert body["version"] == "1.2.0"
        assert body["demo_mode"] is True
        assert body["live_trading_enabled"] is False
        assert body["human_approval_required"] is True
        assert body["execution_mode"] == "DISABLED"
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["x-frame-options"] == "DENY"


def test_web_dashboard_html_static_assets_and_openapi(client: TestClient):
    for route in ("/", "/dashboard"):
        resp = client.get(route)
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
        assert "EzQuant" in resp.text
        assert 'property="og:image"' in resp.text
        assert 'name="twitter:card"' in resp.text
        assert 'rel="manifest"' in resp.text
        assert 'data-lang="vi"' in resp.text
        assert 'data-lang="en"' in resp.text
        assert "price-chart-canvas" in resp.text
        assert "equity-curve-canvas" in resp.text
        assert 'data-tab="backtest"' in resp.text
        assert "btn-sync-public" in resp.text
        assert "sse-status-badge" in resp.text
        assert 'rel="icon"' in resp.text

    fav_resp = client.get("/favicon.ico")
    assert fav_resp.status_code == 200
    assert (
        "image/x-icon" in fav_resp.headers["content-type"]
        or "image/vnd.microsoft.icon" in fav_resp.headers["content-type"]
    )
    assert client.get("/robots.txt").status_code == 200

    for asset in (
        "/static/styles.css",
        "/static/i18n.js",
        "/static/chart.js",
        "/static/app.js",
        "/static/brand/app-icon.svg",
        "/static/brand/favicon-16x16.png",
        "/static/brand/favicon-32x32.png",
        "/static/brand/favicon-48x48.png",
        "/static/brand/manifest.webmanifest",
        "/static/brand/og-card-1200x630.png",
    ):
        resp = client.get(asset)
        assert resp.status_code == 200
        assert len(resp.content) > 100

    # Ensure Windows-safe Vietnamese typography rule is respected (no Georgia/Helvetica Neue first)
    css = client.get("/static/styles.css").text
    assert "'Inter', system-ui, -apple-system, 'Segoe UI', 'Noto Sans', sans-serif" in css
    assert "Georgia" not in css
    assert "Helvetica Neue" not in css

    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200
    openapi = client.get("/openapi.json").json()
    assert openapi["info"]["title"] == "EzQuant"
    assert openapi["info"]["version"] == "1.2.0"


def test_prometheus_metrics_endpoint(client: TestClient):
    # Hit health first so request counters/histograms are recorded
    assert client.get("/health").status_code == 200

    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "text/plain; version=0.0.4" in resp.headers["content-type"]
    text = resp.text
    assert "# TYPE btb_http_requests_total counter" in text
    assert "# TYPE btb_http_request_duration_ms histogram" in text
    assert "# TYPE btb_kill_switch_active gauge" in text
    assert "btb_http_requests_total" in text


def test_dashboard_read_endpoints(client: TestClient):
    overview = client.get("/api/v1/dashboard/overview")
    assert overview.status_code == 200
    ov_data = overview.json()
    assert ov_data["app_version"] == "1.2.0"
    assert len(ov_data["tickers"]) == 3

    candles = client.get("/api/v1/dashboard/candles?symbol=ETHUSDT&timeframe=1h&limit=60")
    assert candles.status_code == 200
    c_data = candles.json()
    assert c_data["symbol"] == "ETHUSDT"
    assert c_data["timeframe"] == "1h"
    assert len(c_data["candles"]) == 60

    bad_candles = client.get("/api/v1/dashboard/candles?symbol=UNKNOWN&timeframe=15m")
    assert bad_candles.status_code == 400

    orders = client.get("/api/v1/dashboard/orders")
    assert orders.status_code == 200
    assert len(orders.json()["positions"]) >= 1
    assert len(orders.json()["proposals"]) >= 1
    assert len(orders.json()["execution_intents"]) >= 1

    reviews = client.get("/api/v1/dashboard/reviews")
    assert reviews.status_code == 200
    assert reviews.json()["policy"]["fail_closed_semantics"] is True
    assert reviews.json()["policy"]["has_exchange_credentials"] is False
    assert len(reviews.json()["reviews"]) >= 3

    risk = client.get("/api/v1/dashboard/risk")
    assert risk.status_code == 200
    r_data = risk.json()
    assert r_data["policy"]["live_trading_enabled"] is False
    assert r_data["circuit_breaker"]["state"] == "CLOSED"
    assert r_data["reconciliation"]["status"] == "CLEAN"
    assert len(r_data["audit_events"]) >= 1

    strategies = client.get("/api/v1/dashboard/strategies")
    assert strategies.status_code == 200
    names = [s["name"] for s in strategies.json()["strategies"]]
    assert "ema_rsi_trend" in names


def test_dashboard_backtest_sse_and_sync_public_endpoints(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    # 1. Backtest API (deterministic synthetic)
    bt_resp = client.post(
        "/api/v1/dashboard/backtest",
        json={
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "bars": 300,
            "source": "synthetic",
            "ema_fast": 20,
            "ema_slow": 50,
            "rsi_min": 50,
            "rsi_max": 68,
            "stop_atr_mult": 1.5,
            "target_rr": 2.0,
        },
    )
    assert bt_resp.status_code == 200
    bt_body = bt_resp.json()
    assert bt_body["symbol"] == "BTCUSDT"
    assert bt_body["source_used"] == "synthetic"
    assert len(bt_body["equity_curve"]) == 300
    assert "sharpe_ratio" in bt_body["metrics"]
    assert "max_drawdown_pct" in bt_body["metrics"]
    assert "profit_factor" in bt_body["metrics"]

    # 2. SSE Stream endpoint emits valid overview event and closes cleanly after max_events=1
    sse_resp = client.get("/api/v1/dashboard/stream?max_events=1&interval_seconds=0.2")
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    assert "event: overview" in sse_resp.text
    data_line = next(line for line in sse_resp.text.splitlines() if line.startswith("data: "))
    parsed_ev = json.loads(data_line.removeprefix("data: "))
    assert parsed_ev["app_version"] == "1.2.0"

    # 3. Read-only Sync Public Market Prices (mocked public client)
    async def _fake_prices(self, symbols):
        return {
            "BTCUSDT": Decimal("98500.00"),
            "ETHUSDT": Decimal("3550.00"),
            "SOLUSDT": Decimal("225.00"),
        }

    monkeypatch.setattr("app.market_data.public_feed.PublicMarketDataClient.fetch_latest_prices", _fake_prices)
    sync_resp = client.post("/api/v1/dashboard/market/sync-public")
    assert sync_resp.status_code == 200
    sync_body = sync_resp.json()
    assert sync_body["synced"] is True
    assert sync_body["live_trading_enabled"] is False
    assert sync_body["prices"]["BTCUSDT"] == 98500.0


def test_dashboard_controls_end_to_end(client: TestClient):
    # Pause & Resume
    assert client.post("/api/v1/dashboard/controls/pause", json={"reason": "QA pause"}).status_code == 200
    assert client.post("/api/v1/dashboard/controls/pause", json={"reason": "Duplicate"}).status_code == 409
    assert client.post("/api/v1/dashboard/controls/resume", json={"reason": "QA resume"}).status_code == 200

    # Kill Switch engage & guarded reset
    assert (
        client.post("/api/v1/dashboard/controls/kill-switch/activate", json={"reason": "QA drill"}).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/dashboard/controls/kill-switch/reset",
            json={"reason": "Bad phrase", "confirmation": "NOPE"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/dashboard/controls/kill-switch/reset",
            json={"reason": "Verified", "confirmation": "I CONFIRM RESET"},
        ).status_code
        == 200
    )

    # Proposal reject flow
    proposals = client.get("/api/v1/dashboard/orders").json()["proposals"]
    pending = [p for p in proposals if p["status"] == "PENDING_APPROVAL"]
    assert len(pending) >= 1
    rej = client.post(
        f"/api/v1/dashboard/proposals/{pending[0]['id']}/reject",
        json={"reason": "QA test reject"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    # Unknown proposal returns 404
    assert (
        client.post("/api/v1/dashboard/proposals/non-existent/reject", json={"reason": "x"}).status_code == 404
    )

    # Simulation tick, reconciliation, and reset
    tick = client.post("/api/v1/dashboard/simulate/tick", json={"steps": 2, "symbol": "BTCUSDT"})
    assert tick.status_code == 200
    assert tick.json()["tick_count"] == 2

    rec = client.post("/api/v1/dashboard/reconcile")
    assert rec.status_code == 200
    assert rec.json()["status"] == "CLEAN"

    rst = client.post("/api/v1/dashboard/simulate/reset")
    assert rst.status_code == 200
    assert rst.json()["overview"]["tick_count"] == 0


def test_non_demo_mode_enforces_server_side_scoped_rbac(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """
    Verify server-side scoped RBAC when APP_DEMO_MODE=false:
    - Missing/invalid API key -> 401
    - TRADER key sending forged `X-Operator-Roles: RISK_MANAGER` -> 403 Forbidden on Kill Switch!
    - TRADER key succeeds on TRADER endpoints (pause/resume)
    - RISK_MANAGER key succeeds on Kill Switch endpoints
    - Simulation endpoints stay forbidden when APP_DEMO_MODE=false
    """
    monkeypatch.setattr(settings, "app_demo_mode", False)
    monkeypatch.setattr(settings, "trader_api_key", SecretStr("trader-scoped-key-1234567890abcdef"))
    monkeypatch.setattr(settings, "risk_manager_api_key", SecretStr("risk-scoped-key-0987654321fedcba"))
    # Inject in-memory backend to test API RBAC layer deterministically without requiring live Postgres
    monkeypatch.setattr(
        "app.api.v1.endpoints.dashboard.get_control_backend",
        lambda: DemoControlBackend(get_demo_engine()),
    )

    # 1. Missing X-API-Key -> 401
    resp = client.post("/api/v1/dashboard/controls/pause", json={"reason": "Unauthorized"})
    assert resp.status_code == 401

    # 2. TRADER key attempting privilege escalation via forged X-Operator-Roles: RISK_MANAGER -> 403!
    forged_headers = {
        "X-API-Key": "trader-scoped-key-1234567890abcdef",
        "X-Operator-Id": "rogue-trader",
        "X-Operator-Roles": "RISK_MANAGER,TRADER",
    }
    ks_act = client.post(
        "/api/v1/dashboard/controls/kill-switch/activate",
        json={"reason": "Attempted privilege escalation"},
        headers=forged_headers,
    )
    assert ks_act.status_code == 403

    ks_reset = client.post(
        "/api/v1/dashboard/controls/kill-switch/reset",
        json={"reason": "Attempted reset", "confirmation": "I CONFIRM RESET"},
        headers=forged_headers,
    )
    assert ks_reset.status_code == 403

    admin_kill = client.post(
        "/api/v1/admin/bot/kill",
        json={"reason": "Admin escalation attempt"},
        headers=forged_headers,
    )
    assert admin_kill.status_code == 403

    # 3. TRADER key works on TRADER-scoped pause/resume even without X-Operator-Roles header
    trader_headers = {
        "X-API-Key": "trader-scoped-key-1234567890abcdef",
        "X-Operator-Id": "valid-trader",
    }
    assert (
        client.post("/api/v1/dashboard/controls/pause", json={"reason": "Desk pause"}, headers=trader_headers)
        .status_code
        == 200
    )
    assert (
        client.post("/api/v1/dashboard/controls/resume", json={"reason": "Desk resume"}, headers=trader_headers)
        .status_code
        == 200
    )

    # 4. RISK_MANAGER key is authorized for Kill Switch activate + reset
    risk_headers = {
        "X-API-Key": "risk-scoped-key-0987654321fedcba",
        "X-Operator-Id": "chief-risk-officer",
    }
    assert (
        client.post(
            "/api/v1/dashboard/controls/kill-switch/activate",
            json={"reason": "Authorized drill"},
            headers=risk_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/dashboard/controls/kill-switch/reset",
            json={"reason": "Drill complete", "confirmation": "I CONFIRM RESET"},
            headers=risk_headers,
        ).status_code
        == 200
    )

    # 5. Simulation tick & public paper sync disabled when APP_DEMO_MODE=false -> 403
    assert (
        client.post("/api/v1/dashboard/simulate/tick", json={"steps": 1}, headers=risk_headers).status_code == 403
    )
    assert client.post("/api/v1/dashboard/market/sync-public", headers=risk_headers).status_code == 403
