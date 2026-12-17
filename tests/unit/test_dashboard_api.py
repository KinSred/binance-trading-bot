import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.config.settings import settings
from app.demo.simulator import reset_demo_engine
from app.main import create_app


@pytest.fixture
def client():
    reset_demo_engine()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def test_version_and_health_endpoints(client: TestClient):
    assert __version__ == "1.0.0"

    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["version"] == "1.0.0"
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
        assert "Binance Trading Bot" in resp.text
        assert 'data-lang="vi"' in resp.text
        assert 'data-lang="en"' in resp.text
        assert "price-chart-canvas" in resp.text

    for asset in ("/static/styles.css", "/static/i18n.js", "/static/chart.js", "/static/app.js"):
        resp = client.get(asset)
        assert resp.status_code == 200
        assert len(resp.text) > 100

    # Ensure Windows-safe Vietnamese typography rule is respected (no Georgia/Helvetica Neue first)
    css = client.get("/static/styles.css").text
    assert "'Inter', system-ui, -apple-system, 'Segoe UI', 'Noto Sans', sans-serif" in css
    assert "Georgia" not in css
    assert "Helvetica Neue" not in css

    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200
    openapi = client.get("/openapi.json").json()
    assert openapi["info"]["version"] == "1.0.0"


def test_dashboard_read_endpoints(client: TestClient):
    overview = client.get("/api/v1/dashboard/overview")
    assert overview.status_code == 200
    ov_data = overview.json()
    assert ov_data["app_version"] == "1.0.0"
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


def test_non_demo_mode_enforces_operator_auth(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "app_demo_mode", False)

    # Missing X-API-Key -> 401
    resp = client.post("/api/v1/dashboard/controls/pause", json={"reason": "Unauthorized"})
    assert resp.status_code == 401

    # Valid key but missing RISK_MANAGER role on kill switch -> 403
    headers = {
        "X-API-Key": settings.secret_key,
        "X-Operator-Id": "trader-only",
        "X-Operator-Roles": "TRADER",
    }
    ks_resp = client.post(
        "/api/v1/dashboard/controls/kill-switch/activate",
        json={"reason": "Not allowed"},
        headers=headers,
    )
    assert ks_resp.status_code == 403

    # Simulation tick disabled when APP_DEMO_MODE=false -> 403
    tick_resp = client.post(
        "/api/v1/dashboard/simulate/tick",
        json={"steps": 1},
        headers={
            "X-API-Key": settings.secret_key,
            "X-Operator-Id": "risk-lead",
            "X-Operator-Roles": "RISK_MANAGER",
        },
    )
    assert tick_resp.status_code == 403
