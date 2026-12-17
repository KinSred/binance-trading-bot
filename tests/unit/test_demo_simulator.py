import pytest

from app.config.settings import Settings
from app.demo.simulator import DemoSimulationEngine


def test_demo_engine_initial_state_and_indicators():
    engine = DemoSimulationEngine(settings=Settings())
    overview = engine.get_overview()

    assert overview["app_version"] == "1.1.0"
    assert overview["demo_mode"] is True
    assert overview["live_trading_enabled"] is False
    assert overview["human_approval_required"] is True
    assert overview["bot_status"]["operational_state"] == "RUNNING_PAPER"
    assert overview["kpis"]["equity"] > 0
    assert set(overview["symbols"]) == {"BTCUSDT", "ETHUSDT", "SOLUSDT"}
    assert overview["reconciliation"]["status"] == "CLEAN"
    assert overview["reconciliation"]["balance_mismatches"] == 0
    assert overview["reconciliation"]["orphan_orders"] == 0


@pytest.mark.parametrize("symbol", ["BTCUSDT", "ETHUSDT", "SOLUSDT"])
@pytest.mark.parametrize("timeframe", ["15m", "1h", "4h"])
def test_demo_engine_candles_and_warmup(symbol: str, timeframe: str):
    engine = DemoSimulationEngine(settings=Settings())
    data = engine.get_candles(symbol=symbol, timeframe=timeframe, limit=80)

    assert data["symbol"] == symbol
    assert data["timeframe"] == timeframe
    assert len(data["candles"]) == 80
    last = data["candles"][-1]
    assert last["ema20"] is not None
    assert last["ema50"] is not None
    assert last["rsi14"] is not None
    assert last["atr14"] is not None
    assert data["latest_signal"]["warmup_complete"] is True
    assert data["latest_signal"]["data_quality_flags"] == []
    # Strategy rule reasons must round raw Decimal values to at most 2 decimals
    import re

    for reason in data["latest_signal"]["reasons"]:
        assert not re.search(r"\d+\.\d{3,}", reason), f"Unformatted decimal in reason: {reason}"


def test_demo_engine_invalid_symbol_and_timeframe():
    engine = DemoSimulationEngine(settings=Settings())
    with pytest.raises(ValueError, match="Unsupported symbol"):
        engine.get_candles(symbol="DOGEUSDT", timeframe="15m")
    with pytest.raises(ValueError, match="Unsupported timeframe"):
        engine.get_candles(symbol="BTCUSDT", timeframe="2m")


@pytest.mark.asyncio
async def test_demo_engine_pause_resume_and_kill_switch_lifecycle():
    engine = DemoSimulationEngine(settings=Settings())

    # Pause & duplicate pause rejection
    status = await engine.pause_bot(reason="Maintenance check", operator_id="qa-op")
    assert status["paused"] is True
    assert status["operational_state"] == "PAUSED"
    with pytest.raises(ValueError, match="already paused"):
        await engine.pause_bot(reason="Duplicate", operator_id="qa-op")

    # Resume & duplicate resume rejection
    status = await engine.resume_bot(reason="Checks passed", operator_id="qa-op")
    assert status["paused"] is False
    with pytest.raises(ValueError, match="not paused"):
        await engine.resume_bot(reason="Duplicate", operator_id="qa-op")

    # Kill Switch engage -> blocks proposal approval -> guarded reset
    ks_status = await engine.activate_kill_switch(reason="Emergency drill", operator_id="risk-op")
    assert ks_status["kill_switch_active"] is True
    assert ks_status["operational_state"] == "HALTED_KILL_SWITCH"

    pending = [p for p in engine.get_orders()["proposals"] if p["status"] == "PENDING_APPROVAL"]
    assert len(pending) >= 1
    with pytest.raises(ValueError, match="Kill Switch is active"):
        await engine.approve_proposal(pending[0]["id"], operator_id="risk-op")

    with pytest.raises(PermissionError, match="I CONFIRM RESET"):
        await engine.reset_kill_switch(reason="Bad phrase", confirmation="WRONG", operator_id="risk-op")

    reset_status = await engine.reset_kill_switch(
        reason="Verified clean", confirmation="I CONFIRM RESET", operator_id="risk-op"
    )
    assert reset_status["kill_switch_active"] is False


@pytest.mark.asyncio
async def test_demo_engine_proposal_approval_tick_and_reset():
    engine = DemoSimulationEngine(settings=Settings())
    pending = [p for p in engine.get_orders()["proposals"] if p["status"] == "PENDING_APPROVAL"]
    assert len(pending) >= 1

    res = await engine.approve_proposal(pending[0]["id"], operator_id="trader-1")
    assert res["status"] == "approved"
    assert res["client_order_id"].startswith("agy-demo-")

    # Cannot double-approve
    with pytest.raises(ValueError, match="terminal state"):
        await engine.approve_proposal(pending[0]["id"], operator_id="trader-1")

    # Step market and verify tick increments
    step_res = await engine.step_market(steps=3, focus_symbol="BTCUSDT")
    assert step_res["tick_count"] == 3
    assert step_res["steps_applied"] == 3

    # Reconciliation executes cleanly
    rec = await engine.run_reconciliation(operator_id="trader-1")
    assert rec["status"] == "CLEAN"
    assert rec["balance_mismatches"] == 0

    # Reset restores baseline tick count
    ov = await engine.reset(operator_id="trader-1")
    assert ov["tick_count"] == 0
