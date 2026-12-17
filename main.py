"""CLI launcher for the Binance Algorithmic Trading Bot API, Dashboard, and Historical Backtester."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from decimal import Decimal

import uvicorn


def _run_backtest_cli(argv: list[str]) -> None:
    from app.backtest.engine import BacktestEngine, BacktestRequest

    parser = argparse.ArgumentParser(
        prog="main.py backtest",
        description="Run deterministic historical backtesting using production Indicator, Strategy, and Risk engines.",
    )
    parser.add_argument("--symbol", default="BTCUSDT", help="Spot pair symbol (default: BTCUSDT)")
    parser.add_argument("--timeframe", default="1h", help="Candle timeframe: 15m, 1h, 4h, 1d (default: 1h)")
    parser.add_argument("--bars", type=int, default=300, help="Number of historical closed bars (default: 300)")
    parser.add_argument(
        "--source",
        choices=["synthetic", "public"],
        default="synthetic",
        help="Candle source: deterministic offline 'synthetic' or read-only Binance 'public' (default: synthetic)",
    )
    parser.add_argument("--strategy", default="ema_rsi_trend", help="Registered strategy name")
    parser.add_argument("--equity", default="25000.00", help="Initial equity in USDT (default: 25000.00)")
    parser.add_argument("--ema-fast", type=int, default=20, help="Fast EMA period (default: 20)")
    parser.add_argument("--ema-slow", type=int, default=50, help="Slow EMA period (default: 50)")
    parser.add_argument("--rsi-min", default="50", help="Minimum RSI(14) entry bound (default: 50)")
    parser.add_argument("--rsi-max", default="68", help="Maximum RSI(14) entry bound (default: 68)")
    parser.add_argument("--stop-atr", default="1.5", help="Stop-loss ATR multiplier (default: 1.5)")
    parser.add_argument("--target-rr", default="2.0", help="Target reward-to-risk ratio (default: 2.0)")
    parser.add_argument("--fee-bps", default="10", help="Simulated spot taker fee in bps per side (default: 10)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print full JSON report")
    args = parser.parse_args(argv)

    request = BacktestRequest(
        symbol=args.symbol,
        timeframe=args.timeframe,
        bars=args.bars,
        source=args.source,
        strategy_name=args.strategy,
        initial_equity=Decimal(str(args.equity)),
        ema_fast=args.ema_fast,
        ema_slow=args.ema_slow,
        rsi_min=Decimal(str(args.rsi_min)),
        rsi_max=Decimal(str(args.rsi_max)),
        stop_atr_mult=Decimal(str(args.stop_atr)),
        target_rr=Decimal(str(args.target_rr)),
        fee_bps=Decimal(str(args.fee_bps)),
    )

    engine = BacktestEngine()
    result = asyncio.run(engine.run(request))

    if args.as_json:
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return

    m = result.metrics
    print(f"=== Backtest Report: {result.symbol} ({result.timeframe}) [{result.source_used}] ===")
    if result.warning:
        print(f"Notice        : {result.warning}")
    print(f"Strategy      : {result.strategy_name} (EMA {args.ema_fast}/{args.ema_slow}, RSI [{args.rsi_min}, {args.rsi_max}])")
    print(f"Bars Loaded   : {result.bars_loaded}")
    print(f"Initial Equity: ${m.initial_equity:,.2f}")
    print(f"Final Equity  : ${m.final_equity:,.2f}")
    print(f"Net PnL       : ${m.net_pnl:+,.2f} ({m.total_return_pct:+.2f}%)")
    print(f"Trades        : {m.total_trades} ({m.winning_trades}W / {m.losing_trades}L) | Win Rate: {m.win_rate_pct:.2f}%")
    print(f"Profit Factor : {m.profit_factor:.2f} | Expectancy: ${m.expectancy:+,.2f} | Avg R: {m.avg_r_multiple:+.2f}R")
    print(f"Max Drawdown  : {m.max_drawdown_pct:.2f}% | Sharpe Ratio: {m.sharpe_ratio:.2f} | Fees: ${m.total_fees:,.2f}")


def main(argv: list[str] | None = None) -> None:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "backtest":
        _run_backtest_cli(raw_argv[1:])
        return

    parser = argparse.ArgumentParser(
        description="Run the Binance Algorithmic Trading Bot API and Web Control Dashboard (or use `main.py backtest`)."
    )
    parser.add_argument("--host", default=os.getenv("APP_HOST", "127.0.0.1"), help="Bind host (default: 127.0.0.1)")
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("APP_PORT", "8000")), help="Bind port (default: 8000)"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Explicitly enable zero-config Paper Simulation Mode (default when APP_DEMO_MODE is unset)",
    )
    parser.add_argument("--reload", action="store_true", help="Enable Uvicorn auto-reload for development")
    args = parser.parse_args(raw_argv)

    if args.demo:
        os.environ["APP_DEMO_MODE"] = "true"

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
