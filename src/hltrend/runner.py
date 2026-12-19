"""One decision cycle for dry-run, testnet, or live. Default path sends no orders."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from hltrend.broker import DryRunBroker, build_broker
from hltrend.config import COIN, INTERVAL, MAX_NOTIONAL_USD, SMALL_STARTING_EQUITY, RunLimits
from hltrend.journal import Journal, max_drawdown
from hltrend.market import fetch_btc_sz_decimals, fetch_candles
from hltrend.models import Position
from hltrend.risk import RiskState, entries_allowed, mark_equity, position_size, utc_day
from hltrend.strategy import compute_features, initial_stop, signal_at, update_trailing_stop


def _limits(mode: str, equity: float) -> RunLimits:
    # Dry-run uses the small live cap. Signed modes still start at the same cap.
    starting = equity if equity > 0 else SMALL_STARTING_EQUITY
    return RunLimits(starting_equity=starting, max_notional_usd=MAX_NOTIONAL_USD)


def run_once(
    mode: str = "dry-run",
    live_flag: bool = False,
    journal_dir: Path | None = None,
    now_ms: int | None = None,
) -> dict[str, Any]:
    journal = Journal(journal_dir or Path("journal") / mode)
    saved = journal.load_state() or {}
    candles = fetch_candles(now_ms=now_ms)
    if len(candles) < 220:
        raise RuntimeError("not enough closed candles")

    broker = build_broker(mode, float(saved.get("equity", SMALL_STARTING_EQUITY)), live_flag)
    if isinstance(broker, DryRunBroker) and saved.get("dry_run"):
        dry = saved["dry_run"]
        broker.cash = float(dry["cash"])
        broker.qty = float(dry["qty"])
        broker.entry = float(dry["entry"])
        broker.orders = list(dry.get("orders", []))
        broker.next_oid = int(dry.get("next_oid", 1))

    if isinstance(broker, DryRunBroker):
        broker.maybe_trigger_stops()

    equity = broker.equity()
    last = candles[-1]
    risk = RiskState.from_dict(saved.get("risk", {}), equity, utc_day(last.close_time))
    mark_equity(risk, equity, last.close_time, _limits(mode, equity))

    position = None
    if saved.get("position"):
        position = Position.from_dict(saved["position"])
    qty_now = broker.position_qty()
    if qty_now == 0:
        position = None

    features = compute_features(candles)
    signal = signal_at(candles, len(candles) - 1, position, features)
    decision = {
        "mode": mode,
        "coin": COIN,
        "interval": INTERVAL,
        "candle_close_time": last.close_time,
        "close": last.close,
        "equity": equity,
        "position_qty": qty_now,
        "signal": signal.action,
        "reason": signal.reason,
        "halted": risk.halted,
        "halt_reason": risk.halt_reason,
        "orders_sent": False,
    }

    # Safety flatten if a hard halt is active.
    if risk.halt_reason in {"max_drawdown", "daily_loss"} and qty_now != 0:
        broker.cancel_all()
        result = broker.market_close()
        decision["orders_sent"] = mode != "dry-run"
        decision["action"] = "flatten_halt"
        journal.record_fill({"event": "flatten_halt", "result": _public_result(result)})
        position = None
    elif position is not None and signal.action == "exit":
        broker.cancel_all()
        result = broker.market_close()
        decision["orders_sent"] = mode != "dry-run"
        decision["action"] = "exit"
        journal.record_fill({"event": "exit", "reason": signal.reason, "result": _public_result(result)})
        position = None
    elif position is None and signal.action in {"enter_long", "enter_short"} and entries_allowed(risk, last.close_time):
        side = "long" if signal.action == "enter_long" else "short"
        is_buy = side == "long"
        entry_ref = last.close
        stop = initial_stop(side, entry_ref, float(signal.atr or 0.0))
        limits = _limits(mode, equity)
        try:
            decimals = fetch_btc_sz_decimals()
        except Exception:
            decimals = 5
        qty = position_size(equity, entry_ref, stop, limits, decimals)
        if qty <= 0:
            decision["action"] = "skip_size"
        else:
            if mode != "dry-run":
                broker.set_leverage()
            open_result = broker.market_open(is_buy, qty)
            stop_result = broker.place_stop(not is_buy, qty, stop)
            decision["orders_sent"] = mode != "dry-run"
            decision["action"] = signal.action
            decision["qty"] = qty
            decision["stop"] = stop
            journal.record_fill(
                {
                    "event": signal.action,
                    "qty": qty,
                    "stop": stop,
                    "open": _public_result(open_result),
                    "stop_order": _public_result(stop_result),
                }
            )
            fill_price = entry_ref
            if isinstance(broker, DryRunBroker) and broker.fills:
                fill_price = float(broker.fills[-1]["price"])
            position = Position(
                side=side,
                qty=qty,
                entry_price=fill_price,
                entry_time=last.close_time,
                stop=stop,
                atr_at_entry=float(signal.atr or 0.0),
                extreme=fill_price,
            )
    elif position is not None:
        update_trailing_stop(position, last)
        # Replace the resting stop if the trail moved.
        open_orders = broker.open_orders()
        current_stop = None
        for order in open_orders:
            trigger = order.get("triggerPx", order.get("trigger_px"))
            if trigger is not None:
                current_stop = float(trigger)
        if current_stop is None or abs(current_stop - position.stop) > 1e-9:
            broker.cancel_all()
            stop_result = broker.place_stop(position.side == "short", position.qty, position.stop)
            decision["orders_sent"] = mode != "dry-run"
            decision["action"] = "trail_stop"
            decision["stop"] = position.stop
            journal.record_event({"event": "trail_stop", "stop": position.stop, "result": _public_result(stop_result)})
        else:
            decision["action"] = "hold"
    else:
        decision["action"] = "hold"

    equity = broker.equity()
    mark_equity(risk, equity, last.close_time, _limits(mode, equity))
    history = saved.get("equity_history", [])
    history.append(equity)
    drawdown = max_drawdown([float(value) for value in history])
    peak = max(float(value) for value in history)
    journal.record_equity(
        {
            "time": last.close_time,
            "equity": equity,
            "peak_equity": peak,
            "drawdown": drawdown,
            "mode": mode,
        }
    )
    journal.record_event(decision)

    state: dict[str, Any] = {
        "mode": mode,
        "equity": equity,
        "drawdown": drawdown,
        "risk": risk.to_dict(),
        "position": None if position is None else position.to_dict(),
        "equity_history": history[-5000:],
        "updated_candle": last.close_time,
    }
    if isinstance(broker, DryRunBroker):
        state["dry_run"] = {
            "cash": broker.cash,
            "qty": broker.qty,
            "entry": broker.entry,
            "orders": broker.orders,
            "next_oid": broker.next_oid,
        }
    journal.save_state(state)
    decision["equity_after"] = equity
    decision["drawdown"] = drawdown
    decision["journal"] = str(journal.directory)
    return decision


def run_loop(mode: str, live_flag: bool, journal_dir: Path | None, poll_seconds: int = 60) -> None:
    last_candle = None
    while True:
        decision = run_once(mode=mode, live_flag=live_flag, journal_dir=journal_dir)
        if decision["candle_close_time"] != last_candle:
            print(decision, flush=True)
            last_candle = decision["candle_close_time"]
        time.sleep(poll_seconds)


def _public_result(result: Any) -> Any:
    """Drop anything that could echo a secret. Broker results should not contain keys."""
    return result
