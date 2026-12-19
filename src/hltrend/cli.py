from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from hltrend.backtest import run_backtest
from hltrend.config import (
    MAX_NOTIONAL_USD,
    RESEARCH_STARTING_EQUITY,
    SMALL_STARTING_EQUITY,
    RunLimits,
)
from hltrend.market import fetch_candles
from hltrend.runner import run_loop, run_once


def _ms_to_iso(timestamp_ms: int) -> str:
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).isoformat()


def cmd_backtest(args: argparse.Namespace) -> int:
    candles = fetch_candles(lookback_bars=5000)
    # Large notional cap lets the 1x equity cap bind as equity changes.
    research = run_backtest(
        candles,
        RunLimits(starting_equity=RESEARCH_STARTING_EQUITY, max_notional_usd=1_000_000_000.0),
    )
    small = run_backtest(
        candles,
        RunLimits(starting_equity=SMALL_STARTING_EQUITY, max_notional_usd=MAX_NOTIONAL_USD),
    )
    report = {
        "source": "Hyperliquid mainnet candleSnapshot",
        "coin": "BTC",
        "interval": "4h",
        "closed_bars": len(candles),
        "first_open_utc": _ms_to_iso(candles[0].open_time),
        "last_close_utc": _ms_to_iso(candles[-1].close_time),
        "costs": {"taker_fee": 0.00045, "slippage": 0.0002, "funding": "not modeled"},
        "research_1x": research.summary(),
        "small_size": small.summary(),
        "notes": [
            "Signals use closed candles only and fill at the next open.",
            "Stops are checked on the next bar high/low.",
            "Funding payments are omitted.",
            "No orders were sent.",
        ],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    trades_path = out.with_name("backtest-trades.json")
    trades_path.write_text(
        json.dumps({"research_1x": research.trades, "small_size": small.trades}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    mode = args.mode
    if args.live:
        mode = "live"
    journal_dir = Path(args.journal) if args.journal else Path("journal") / mode
    if args.loop:
        run_loop(mode=mode, live_flag=args.live, journal_dir=journal_dir, poll_seconds=args.poll)
        return 0
    decision = run_once(mode=mode, live_flag=args.live, journal_dir=journal_dir)
    print(json.dumps(decision, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Hyperliquid BTC 4h trend strategy")
    sub = parser.add_subparsers(dest="command", required=True)

    backtest = sub.add_parser("backtest", help="Replay historical Hyperliquid candles")
    backtest.add_argument("--out", default="reports/backtest.json")
    backtest.set_defaults(func=cmd_backtest)

    run = sub.add_parser("run", help="Evaluate the latest closed candle")
    run.add_argument("--mode", choices=["dry-run", "testnet", "live"], default="dry-run")
    run.add_argument("--live", action="store_true", help="Required together with live env vars")
    run.add_argument("--loop", action="store_true")
    run.add_argument("--poll", type=int, default=60)
    run.add_argument("--journal", default="")
    run.set_defaults(func=cmd_run)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "mode", None) == "live" and not getattr(args, "live", False):
        parser.error("live mode requires --live")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
