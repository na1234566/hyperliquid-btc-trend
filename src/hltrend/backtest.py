"""Bar replay on closed Hyperliquid candles. No orders are sent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hltrend.config import SLIPPAGE, TAKER_FEE, RunLimits
from hltrend.journal import max_drawdown
from hltrend.models import Candle, Position
from hltrend.risk import (
    RiskState,
    entries_allowed,
    mark_equity,
    position_size,
    record_closed_trade,
    utc_day,
)
from hltrend.strategy import (
    compute_features,
    initial_stop,
    signal_at,
    stop_fill_price,
    stop_hit,
    update_trailing_stop,
)


@dataclass
class BacktestResult:
    starting_equity: float
    ending_equity: float
    total_return: float
    trade_count: int
    max_drawdown: float
    max_drawdown_usd: float
    wins: int
    losses: int
    fees: float
    bars: int
    first_open_time: int
    last_close_time: int
    halt_reason: str
    trades: list[dict[str, Any]]
    equity_curve: list[dict[str, Any]]

    def summary(self) -> dict[str, Any]:
        return {
            "starting_equity": round(self.starting_equity, 6),
            "ending_equity": round(self.ending_equity, 6),
            "total_return": round(self.total_return, 6),
            "trade_count": self.trade_count,
            "max_drawdown": round(self.max_drawdown, 6),
            "max_drawdown_usd": round(self.max_drawdown_usd, 6),
            "wins": self.wins,
            "losses": self.losses,
            "fees": round(self.fees, 6),
            "bars": self.bars,
            "first_open_time": self.first_open_time,
            "last_close_time": self.last_close_time,
            "halt_reason": self.halt_reason,
        }


def _apply_slippage(price: float, is_buy: bool) -> float:
    return price * (1.0 + SLIPPAGE if is_buy else 1.0 - SLIPPAGE)


def run_backtest(candles: list[Candle], limits: RunLimits) -> BacktestResult:
    if len(candles) < 3:
        raise ValueError("need more candles")

    features = compute_features(candles)
    cash = limits.starting_equity
    position: Position | None = None
    pending: dict[str, Any] | None = None
    fees = 0.0
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    risk = RiskState(
        peak_equity=cash,
        day_start_equity=cash,
        day_id=utc_day(candles[0].open_time),
    )

    def equity_at(price: float) -> float:
        if position is None:
            return cash
        direction = 1.0 if position.side == "long" else -1.0
        return cash + direction * position.qty * (price - position.entry_price)

    def close_position(price: float, time_ms: int, reason: str) -> None:
        nonlocal cash, position, fees
        assert position is not None
        is_buy = position.side == "short"
        fill = _apply_slippage(price, is_buy)
        fee = position.qty * fill * TAKER_FEE
        direction = 1.0 if position.side == "long" else -1.0
        pnl = direction * position.qty * (fill - position.entry_price) - fee
        # Entry fee was already deducted when the position opened.
        cash += direction * position.qty * (fill - position.entry_price) - fee
        fees += fee
        trades.append(
            {
                "side": position.side,
                "qty": position.qty,
                "entry_time": position.entry_time,
                "exit_time": time_ms,
                "entry_price": position.entry_price,
                "exit_price": fill,
                "pnl": pnl,
                "reason": reason,
            }
        )
        record_closed_trade(risk, pnl, limits, time_ms)
        position = None

    for index in range(len(candles) - 1):
        signal_bar = candles[index]
        exec_bar = candles[index + 1]

        # Execute the previous close's decision at the next open.
        if pending is not None:
            action = pending["action"]
            if action == "exit" and position is not None:
                close_position(exec_bar.open, exec_bar.open_time, pending["reason"])
            elif action in {"enter_long", "enter_short"} and position is None and entries_allowed(risk, exec_bar.open_time):
                side = "long" if action == "enter_long" else "short"
                is_buy = side == "long"
                fill = _apply_slippage(exec_bar.open, is_buy)
                stop = initial_stop(side, fill, pending["atr"])
                equity = equity_at(exec_bar.open)
                qty = position_size(equity, fill, stop, limits)
                if qty > 0:
                    fee = qty * fill * TAKER_FEE
                    cash -= fee
                    fees += fee
                    position = Position(
                        side=side,
                        qty=qty,
                        entry_price=fill,
                        entry_time=exec_bar.open_time,
                        stop=stop,
                        atr_at_entry=pending["atr"],
                        extreme=fill,
                    )
            pending = None

        # Intrabar stop on the execution bar, using the stop known at the prior close.
        if position is not None and stop_hit(position, exec_bar):
            close_position(stop_fill_price(position, exec_bar), exec_bar.close_time, "stop")

        equity = equity_at(exec_bar.close)
        mark_equity(risk, equity, exec_bar.close_time, limits)
        if risk.halt_reason in {"max_drawdown", "daily_loss"} and position is not None:
            close_position(exec_bar.close, exec_bar.close_time, risk.halt_reason)
            equity = cash

        if position is not None:
            update_trailing_stop(position, exec_bar)

        signal = signal_at(candles, index + 1, position, features)
        if position is not None and signal.action == "exit":
            pending = {"action": "exit", "reason": signal.reason}
        elif position is None and signal.action in {"enter_long", "enter_short"} and entries_allowed(risk, exec_bar.close_time):
            pending = {"action": signal.action, "reason": signal.reason, "atr": signal.atr}

        equity_curve.append(
            {
                "time": exec_bar.close_time,
                "equity": equity_at(exec_bar.close),
                "drawdown": 0.0,
            }
        )

    if position is not None:
        last = candles[-1]
        close_position(last.close, last.close_time, "end_of_data")

    equities = [point["equity"] for point in equity_curve] or [limits.starting_equity]
    peak = equities[0]
    worst_usd = 0.0
    for point in equity_curve:
        peak = max(peak, point["equity"])
        dd = 0.0 if peak <= 0 else (peak - point["equity"]) / peak
        point["drawdown"] = dd
        worst_usd = max(worst_usd, peak - point["equity"])

    ending = cash
    wins = sum(1 for trade in trades if trade["pnl"] > 0)
    losses = sum(1 for trade in trades if trade["pnl"] <= 0)
    return BacktestResult(
        starting_equity=limits.starting_equity,
        ending_equity=ending,
        total_return=(ending / limits.starting_equity) - 1.0,
        trade_count=len(trades),
        max_drawdown=max_drawdown(equities),
        max_drawdown_usd=worst_usd,
        wins=wins,
        losses=losses,
        fees=fees,
        bars=len(candles),
        first_open_time=candles[0].open_time,
        last_close_time=candles[-1].close_time,
        halt_reason=risk.halt_reason if risk.halt_reason == "max_drawdown" else "",
        trades=trades,
        equity_curve=equity_curve,
    )
