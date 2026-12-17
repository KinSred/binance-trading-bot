"""Comprehensive unit test suite for Binance Trading Bot v1.1.0 features and P0 fixes."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.ai.client import FailClosedNoKeyReviewerClient, FakeAIReviewerClient, OpenAIReviewerClient
from app.ai.schemas import AIReviewerOutput
from app.backtest.engine import BacktestEngine, BacktestRequest, generate_synthetic_candles
from app.config.settings import Settings, settings
from app.core.metrics import PrometheusMetrics
from app.main import create_app
from app.market_data.public_feed import PublicFeedError, PublicMarketDataClient
from app.models.ai import AIReview
from app.models.bot import BotState, DailyRiskState, KillSwitchState
from app.models.market import MarketSnapshot
from app.models.order import Position
from app.models.risk import ExchangeRuleSnapshot, PortfolioSnapshot
from app.models.strategy import StrategyCandidate
from app.models.trading_workflow import ProposalApproval, TradeProposal
from app.notifications.webhooks import WebhookNotifier, redact_webhook_url
from app.services.control_service import (
    DemoControlBackend,
    PostgresControlBackend,
    get_control_backend,
)
from app.strategy.engine import StrategyEngine
from app.strategy.registry import StrategyParams, strategy_registry
from app.strategy.schemas import (
    AIReviewVerdict,
    CandidateAction,
    PositionContext,
    StrategyCandidateDTO,
)
from app.worker import MarketDataWorker, build_production_ai_client
from main import main as cli_main

# ---------------------------------------------------------------------------
# 1. Strategy Registry
# ---------------------------------------------------------------------------


def test_strategy_registry_default_matches_strategy_engine_deterministically():
    strat = strategy_registry.create("ema_rsi_trend")
    legacy = StrategyEngine()
    assert strat.config_hash == legacy.config_hash

    snap = MarketSnapshot(
        id=uuid.uuid4(),
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
        indicator_version="1.0.0",
        input_hash="snap-hash",
        source_candle_updated_at=datetime.now(UTC),
        calculation_revision=1,
        close=Decimal("105"),
        volume=Decimal("1500"),
        ema20=Decimal("100"),
        ema50=Decimal("95"),
        rsi14=Decimal("60"),
        atr14=Decimal("4"),
        volume_sma20=Decimal("1000"),
        warmup_complete=True,
        data_quality_flags=[],
    )
    eval_t = snap.candle_close_time + timedelta(seconds=5)
    c1 = strat.evaluate(snap, PositionContext(is_open=False), eval_t)
    c2 = legacy.evaluate(snap, PositionContext(is_open=False), eval_t)
    assert c1.action == c2.action == CandidateAction.ENTER_LONG
    assert c1.reasons == c2.reasons


def test_strategy_registry_custom_params_and_validation():
    custom = strategy_registry.create(
        "ema_rsi_trend",
        StrategyParams(ema_fast=10, ema_slow=30, rsi_min=Decimal("45"), rsi_max=Decimal("75")),
    )
    assert custom.config_hash != StrategyEngine().config_hash

    snap = MarketSnapshot(
        id=uuid.uuid4(),
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="1h",
        candle_close_time=datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
        indicator_version="1.0.0",
        input_hash="snap-custom",
        source_candle_updated_at=datetime.now(UTC),
        calculation_revision=1,
        close=Decimal("105"),
        volume=Decimal("1500"),
        ema20=Decimal("100"),
        ema50=Decimal("95"),
        rsi14=Decimal("72"),  # Rejected by default [50, 68], allowed by [45, 75]
        atr14=Decimal("4"),
        volume_sma20=Decimal("1000"),
        warmup_complete=True,
        data_quality_flags=[],
    )
    res = custom.evaluate(snap, PositionContext(is_open=False), snap.candle_close_time + timedelta(seconds=1))
    assert res.action == CandidateAction.ENTER_LONG

    with pytest.raises(ValidationError):
        StrategyParams(ema_fast=50, ema_slow=20)

    with pytest.raises(KeyError):
        strategy_registry.create("does_not_exist")


# ---------------------------------------------------------------------------
# 2. Historical Backtesting Engine & CLI
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_backtest_engine_synthetic_deterministic_and_decimal_metrics():
    engine = BacktestEngine()
    req = BacktestRequest(symbol="BTCUSDT", timeframe="1h", bars=300, source="synthetic")

    r1 = await engine.run(req)
    r2 = await engine.run(req)

    assert r1.source_used == "synthetic"
    assert r1.bars_loaded == 300
    assert len(r1.equity_curve) == 300
    assert r1.metrics.total_trades >= 1
    assert isinstance(r1.metrics.net_pnl, Decimal)
    assert isinstance(r1.metrics.sharpe_ratio, Decimal)
    assert isinstance(r1.metrics.max_drawdown_pct, Decimal)
    assert isinstance(r1.metrics.profit_factor, Decimal)
    assert isinstance(r1.metrics.expectancy, Decimal)
    assert r1.metrics == r2.metrics
    assert len(r1.trades) == r1.metrics.total_trades


@pytest.mark.asyncio
async def test_backtest_engine_public_source_and_offline_fallback():
    # Mock public client returning synthetic-shaped kline rows
    synthetic = generate_synthetic_candles("ETHUSDT", "1h", bars=120)

    class StubPublicClient(PublicMarketDataClient):
        async def fetch_klines(self, symbol: str, interval: str = "1h", limit: int = 300):
            return synthetic

    engine = BacktestEngine(public_client=StubPublicClient())
    req = BacktestRequest(symbol="ETHUSDT", timeframe="1h", bars=120, source="public")
    res = await engine.run(req)
    assert res.source_used == "public"
    assert res.warning is None
    assert res.bars_loaded == 120

    # Offline public feed: raises when fallback_to_synthetic=False, cleanly falls back when True
    class OfflinePublicClient(PublicMarketDataClient):
        async def fetch_klines(self, symbol: str, interval: str = "1h", limit: int = 300):
            raise PublicFeedError("Network unreachable")

    offline_engine = BacktestEngine(public_client=OfflinePublicClient())
    with pytest.raises(PublicFeedError):
        await offline_engine.run(
            BacktestRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                bars=120,
                source="public",
                fallback_to_synthetic=False,
            )
        )

    fallback_res = await offline_engine.run(
        BacktestRequest(
            symbol="BTCUSDT",
            timeframe="1h",
            bars=120,
            source="public",
            fallback_to_synthetic=True,
        )
    )
    assert fallback_res.source_used == "synthetic_fallback"
    assert fallback_res.warning is not None
    assert "synthetic" in fallback_res.warning.lower()


def test_cli_backtest_subcommand_json_output(capsys):
    cli_main(["backtest", "--symbol", "BTCUSDT", "--timeframe", "1h", "--bars", "200", "--source", "synthetic", "--json"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["symbol"] == "BTCUSDT"
    assert payload["timeframe"] == "1h"
    assert payload["bars_loaded"] == 200
    assert "metrics" in payload
    assert "equity_curve" in payload


# ---------------------------------------------------------------------------
# 3. Read-Only Public Market Feed Client
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_public_market_data_client_parses_closed_klines_and_prices():
    now_ms = int(datetime.now(UTC).timestamp() * 1000)
    closed_open = now_ms - 7_200_000
    closed_close = now_ms - 3_600_000
    future_open = now_ms - 60_000
    future_close = now_ms + 3_540_000  # still forming -> must be excluded

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert "X-MBX-APIKEY" not in request.headers
        if request.url.path == "/api/v3/klines":
            return httpx.Response(
                200,
                json=[
                    [closed_open, "94000", "94500", "93800", "94250", "120.5", closed_close, "11357125", 450],
                    [future_open, "94250", "94600", "94100", "94400", "50.0", future_close, "4720000", 120],
                ],
            )
        if request.url.path == "/api/v3/ticker/price":
            return httpx.Response(200, json={"symbol": "BTCUSDT", "price": "95100.25"})
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        feed = PublicMarketDataClient(base_url="https://data-api.binance.vision", client=http_client)
        candles = await feed.fetch_klines("BTCUSDT", "1h", limit=50)
        assert len(candles) == 1
        assert candles[0].close == Decimal("94250")
        assert candles[0].is_closed is True

        prices = await feed.fetch_latest_prices(["BTCUSDT"])
        assert prices["BTCUSDT"] == Decimal("95100.25")


# ---------------------------------------------------------------------------
# 4. Prometheus Metrics & Webhook Notifier
# ---------------------------------------------------------------------------


def test_prometheus_metrics_exposition_format():
    pm = PrometheusMetrics()
    pm.increment_counter("btb_signals_generated_total", tags={"symbol": "BTCUSDT", "action": "ENTER_LONG"})
    pm.set_gauge("btb_kill_switch_active", 1.0)
    pm.observe_duration("btb_http_request_duration_ms", 12.5, tags={"path": "/health"})

    out = pm.render_prometheus()
    assert "# TYPE btb_signals_generated_total counter" in out
    assert 'btb_signals_generated_total{action="ENTER_LONG",symbol="BTCUSDT"} 1' in out
    assert "# TYPE btb_kill_switch_active gauge" in out
    assert "btb_kill_switch_active 1" in out
    assert "# TYPE btb_http_request_duration_ms histogram" in out
    assert 'btb_http_request_duration_ms_bucket{path="/health",le="25"} 1' in out
    assert 'btb_http_request_duration_ms_count{path="/health"} 1' in out


def test_webhook_url_redaction_strips_tokens_and_queries():
    discord = "https://discord.com/api/webhooks/123456789/super-secret-token-xyz?wait=true"
    telegram = "https://api.telegram.org/bot998877:AAHsecretTokenValue/sendMessage"
    generic = "https://hooks.example.com/notify?token=abc123"

    red_d = redact_webhook_url(discord)
    red_t = redact_webhook_url(telegram)
    red_g = redact_webhook_url(generic)

    assert "super-secret-token-xyz" not in red_d
    assert "wait=true" not in red_d
    assert "AAHsecretTokenValue" not in red_t
    assert "abc123" not in red_g


@pytest.mark.asyncio
async def test_webhook_notifier_dispatches_to_all_channels_and_handles_failures():
    received: list[tuple[str, dict]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        received.append((str(request.url), json.loads(request.content.decode())))
        if "discord.com" in str(request.url):
            return httpx.Response(500)  # Simulated failure should not raise
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        notifier = WebhookNotifier(
            webhook_url="https://hooks.example.com/alert",
            discord_webhook_url="https://discord.com/api/webhooks/1234/secret_tok",
            telegram_bot_token="123:secret_tg",
            telegram_chat_id="-10012345",
            timeout_seconds=5.0,
            client=http_client,
        )
        assert notifier.is_configured is True
        results = await notifier.notify(
            event_type="KILL_SWITCH_ACTIVATED",
            title="Kill Switch",
            message="Halted by risk officer",
            severity="CRITICAL",
            metadata={"operator": "cro"},
        )
        assert results == {"generic": True, "discord": False, "telegram": True}
        assert len(received) == 3


# ---------------------------------------------------------------------------
# 5. Unified Control Service Dispatch, Postgres Backend & Admin Approve
# ---------------------------------------------------------------------------


def test_control_backend_dispatch_by_demo_mode():
    demo_cfg = Settings(app_demo_mode=True)
    prod_cfg = Settings(app_demo_mode=False, secret_key="z9X!vB2nM7qW4eR8tY5uI3oP6aS0dF1g")

    assert isinstance(get_control_backend(demo_cfg), DemoControlBackend)
    assert isinstance(get_control_backend(prod_cfg), PostgresControlBackend)


@pytest.mark.asyncio
async def test_postgres_control_backend_reads_and_pauses_via_async_session():
    bot_state = BotState(paused=False, version=1)
    ks_state = KillSwitchState(active=False, version=1)

    class FakeResult:
        def __init__(self, scalar=None, items=None):
            self._scalar = scalar
            self._items = items if items is not None else []

        def scalar_one_or_none(self):
            return self._scalar

        def scalars(self):
            items = self._items

            class _Scalars:
                def all(self):
                    return items

                def first(self):
                    return items[0] if items else None

            return _Scalars()

    class FakeSession:
        def __init__(self):
            self.added = []
            self.committed = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def add(self, obj):
            self.added.append(obj)

        async def flush(self):
            return None

        async def commit(self):
            self.committed = True

        async def execute(self, stmt):
            sql = str(stmt)
            if "FROM bot_states" in sql:
                return FakeResult(scalar=bot_state)
            if "FROM kill_switch_states" in sql:
                return FakeResult(scalar=ks_state)
            return FakeResult(scalar=None, items=[])

    session_obj = FakeSession()
    cfg = Settings(app_demo_mode=False, secret_key="z9X!vB2nM7qW4eR8tY5uI3oP6aS0dF1g")
    backend = PostgresControlBackend(session_factory=lambda: session_obj, cfg=cfg)  # type: ignore[arg-type]

    overview = await backend.get_overview()
    assert overview["demo_mode"] is False
    assert overview["bot_status"]["operational_state"] == "RUNNING_POSTGRES"

    paused_status = await backend.pause_bot(reason="DB maintenance", operator_id="ops-pg")
    assert paused_status["paused"] is True
    assert bot_state.paused is True
    assert session_obj.committed is True


def test_admin_approve_proposal_replaces_501_with_real_approval_service(monkeypatch: pytest.MonkeyPatch):
    proposal_id = uuid.uuid4()
    approval_id = uuid.uuid4()

    proposal = TradeProposal(
        id=proposal_id,
        reviewed_signal_id=uuid.uuid4(),
        strategy_candidate_id=uuid.uuid4(),
        status="PENDING_APPROVAL",
        symbol="BTCUSDT",
        side="BUY",
        order_type="LIMIT",
        quantity=Decimal("0.01"),
        entry_price=Decimal("94000"),
        stop_loss_price=Decimal("93400"),
        take_profit_price=Decimal("95200"),
        risk_amount=Decimal("6.00"),
        idempotency_key=f"prop_{proposal_id}",
    )

    class _FakeSession:
        def __init__(self):
            self.committed = False
            self.added = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def add(self, obj):
            self.added.append(obj)

        async def commit(self):
            self.committed = True

        async def rollback(self):
            return None

        async def execute(self, stmt):
            res = MagicMock()
            res.scalar_one_or_none.return_value = proposal
            return res

    fake_session = _FakeSession()
    monkeypatch.setattr("app.api.v1.endpoints.admin.async_session_maker", lambda: fake_session)
    monkeypatch.setattr(
        "app.api.v1.endpoints.admin.build_fresh_proposal_context",
        AsyncMock(return_value=MagicMock()),
    )
    mock_approval = ProposalApproval(
        id=approval_id,
        proposal_id=proposal_id,
        operator_id="trader-1",
        decision="APPROVED",
        reason="Manually approved",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.admin.ProposalApprovalService.approve_proposal",
        AsyncMock(return_value=mock_approval),
    )
    monkeypatch.setattr(settings, "trader_api_key", SecretStr("trader-admin-key-1234567890"))

    app = create_app()
    with TestClient(app) as tc:
        resp = tc.post(
            f"/api/v1/admin/proposals/{proposal_id}/approve",
            json={},
            headers={
                "X-API-Key": "trader-admin-key-1234567890",
                "X-Operator-Id": "trader-1",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "success"
        assert body["approval_id"] == str(approval_id)
        assert fake_session.committed is True


# ---------------------------------------------------------------------------
# 6. MarketDataWorker AI Selection & Full Risk -> Proposal Pipeline
# ---------------------------------------------------------------------------


def test_worker_ai_client_factory_fails_closed_without_key():
    no_key_cfg = Settings(openai_api_key=SecretStr(""))
    assert isinstance(build_production_ai_client(no_key_cfg), FailClosedNoKeyReviewerClient)

    placeholder_cfg = Settings(openai_api_key=SecretStr("sk-your_openai_api_key_here"))
    assert isinstance(build_production_ai_client(placeholder_cfg), FailClosedNoKeyReviewerClient)

    real_cfg = Settings(openai_api_key=SecretStr("sk-live-real-key-abcdef123456"))
    client = build_production_ai_client(real_cfg)
    assert isinstance(client, OpenAIReviewerClient)


@pytest.mark.asyncio
async def test_worker_routes_confirmed_ai_review_to_risk_service_and_audit(monkeypatch: pytest.MonkeyPatch):
    added_records: list[object] = []

    class _FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def add(self, obj):
            if getattr(obj, "id", None) is None and hasattr(obj, "id"):
                obj.id = uuid.uuid4()
            added_records.append(obj)

        async def flush(self):
            return None

        async def commit(self):
            return None

        async def execute(self, stmt):
            sql = str(stmt)
            res = MagicMock()
            if "FROM positions" in sql:
                open_pos = Position(
                    symbol="BTCUSDT",
                    side="LONG",
                    quantity=Decimal("0.05"),
                    entry_price=Decimal("93000"),
                    status="OPEN",
                )
                res.scalar_one_or_none.return_value = open_pos
                return res
            if "FROM kill_switch_states" in sql:
                res.scalar_one_or_none.return_value = KillSwitchState(active=False)
                return res
            if "FROM bot_states" in sql:
                res.scalar_one_or_none.return_value = BotState(paused=False)
                return res
            if "FROM portfolio_snapshots" in sql:
                res.scalar_one_or_none.return_value = PortfolioSnapshot(
                    id=uuid.uuid4(),
                    account_reference="test-acc",
                    starting_equity=Decimal("25000"),
                    current_equity=Decimal("25000"),
                    peak_equity=Decimal("25000"),
                    realized_pnl=Decimal("0"),
                    unrealized_pnl=Decimal("0"),
                )
                return res
            if "FROM exchange_rule_snapshots" in sql:
                res.scalar_one_or_none.return_value = ExchangeRuleSnapshot(
                    id=uuid.uuid4(),
                    exchange="binance_testnet",
                    symbol="BTCUSDT",
                    tradable_status="TRADING",
                    limit_quantity_step=Decimal("0.0001"),
                    minimum_quantity=Decimal("0.0001"),
                    maximum_quantity=Decimal("1000"),
                    minimum_notional=Decimal("10"),
                )
                return res
            if "FROM daily_risk_states" in sql:
                res.scalar_one_or_none.return_value = DailyRiskState(
                    id=uuid.uuid4(),
                    account_reference="test-acc",
                    exchange="binance_testnet",
                    trading_day_utc=datetime.now(UTC).strftime("%Y-%m-%d"),
                )
                return res
            res.scalar_one_or_none.return_value = None
            res.scalars.return_value.all.return_value = []
            return res

    worker = MarketDataWorker(
        cfg=Settings(),
        session_factory=lambda: _FakeSession(),  # type: ignore[arg-type]
        ai_client=FakeAIReviewerClient(),
    )

    # 1. Verify _load_position_context reads real open Position from DB
    pos_ctx = await worker._load_position_context(_FakeSession(), "BTCUSDT")  # type: ignore[arg-type]
    assert pos_ctx.is_open is True
    assert pos_ctx.entry_price == Decimal("93000")
    assert pos_ctx.quantity == Decimal("0.05")

    # 2. Verify _route_confirmed_signal_to_risk creates TradeProposal + AuditEvent
    snap = MarketSnapshot(
        id=uuid.uuid4(),
        exchange="binance_testnet",
        symbol="BTCUSDT",
        timeframe="15m",
        candle_close_time=datetime.now(UTC),
        indicator_version="1.0.0",
        input_hash="h",
        source_candle_updated_at=datetime.now(UTC),
        calculation_revision=1,
        close=Decimal("94000"),
        volume=Decimal("250"),
        ema20=Decimal("93800"),
        ema50=Decimal("93200"),
        rsi14=Decimal("58"),
        atr14=Decimal("400"),
        volume_sma20=Decimal("200"),
        warmup_complete=True,
        data_quality_flags=[],
    )
    cand_id = uuid.uuid4()
    candidate_dto = StrategyCandidateDTO(
        id=cand_id,
        market_snapshot_id=snap.id,
        strategy_version="1.0.0",
        strategy_config_hash="cfg",
        input_hash="h",
        supersedes_candidate_id=None,
        action=CandidateAction.ENTER_LONG,
        confidence=1.0,
        reasons=["All entry conditions met"],
        created_at=datetime.now(UTC),
    )
    saved_review = AIReview(
        id=uuid.uuid4(),
        strategy_candidate_id=cand_id,
        input_hash="h",
        prompt_version="1.1",
        schema_version="1.0",
        model="o3-mini",
        model_config_hash="mcfg",
        verdict="CONFIRM",
        confidence=0.91,
        reasoning=["Clean trend"],
        market_regime="trending_up",
        warnings=[],
    )
    ai_output = AIReviewerOutput(
        verdict=AIReviewVerdict.CONFIRM,
        confidence=0.91,
        reasoning=["Clean trend"],
        market_regime="trending_up",
        warnings=[],
    )

    await worker._route_confirmed_signal_to_risk(snap, candidate_dto, saved_review, ai_output)

    proposals = [r for r in added_records if isinstance(r, TradeProposal)]
    audits = [r for r in added_records if getattr(r, "action", None) == "PROPOSAL_CREATED"]
    assert len(proposals) == 1
    assert proposals[0].status == "PENDING_APPROVAL"
    assert proposals[0].reviewed_signal_id == saved_review.id
    assert len(audits) == 1

    # Suppress unused import warning on StrategyCandidate
    assert StrategyCandidate.__tablename__ == "strategy_candidates"
