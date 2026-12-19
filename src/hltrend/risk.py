from __future__ import annotations

import math
from dataclasses import dataclass

from hltrend.config import SZ_DECIMALS, RunLimits


def floor_size(qty: float, decimals: int = SZ_DECIMALS) -> float:
    factor = 10**decimals
    return math.floor(qty * factor + 1e-12) / factor


def position_size(
    equity: float,
    entry: float,
    stop: float,
    limits: RunLimits,
    sz_decimals: int = SZ_DECIMALS,
) -> float:
    """Risk a fixed fraction of equity, then cap notional and leverage."""
    if equity <= 0 or entry <= 0:
        return 0.0
    stop_distance = abs(entry - stop)
    if stop_distance <= 0:
        return 0.0
    risk_qty = (equity * limits.risk_fraction) / stop_distance
    max_notional = min(equity * limits.leverage, limits.max_notional_usd)
    cap_qty = max_notional / entry
    qty = floor_size(min(risk_qty, cap_qty), sz_decimals)
    if qty * entry < limits.min_notional_usd:
        return 0.0
    return qty


@dataclass
class RiskState:
    peak_equity: float
    day_start_equity: float
    day_id: str
    consecutive_losses: int = 0
    halted: bool = False
    halt_reason: str = ""
    pause_entries_until_day: str = ""

    def to_dict(self) -> dict:
        return {
            "peak_equity": self.peak_equity,
            "day_start_equity": self.day_start_equity,
            "day_id": self.day_id,
            "consecutive_losses": self.consecutive_losses,
            "halted": self.halted,
            "halt_reason": self.halt_reason,
            "pause_entries_until_day": self.pause_entries_until_day,
        }

    @classmethod
    def from_dict(cls, row: dict, equity: float, day_id: str) -> "RiskState":
        return cls(
            peak_equity=float(row.get("peak_equity", equity)),
            day_start_equity=float(row.get("day_start_equity", equity)),
            day_id=str(row.get("day_id", day_id)),
            consecutive_losses=int(row.get("consecutive_losses", 0)),
            halted=bool(row.get("halted", False)),
            halt_reason=str(row.get("halt_reason", "")),
            pause_entries_until_day=str(row.get("pause_entries_until_day", "")),
        )


def utc_day(timestamp_ms: int) -> str:
    return str(timestamp_ms // 86_400_000)


def mark_equity(state: RiskState, equity: float, timestamp_ms: int, limits: RunLimits) -> RiskState:
    day = utc_day(timestamp_ms)
    if day != state.day_id:
        state.day_id = day
        state.day_start_equity = equity
        if state.halt_reason == "daily_loss":
            state.halted = False
            state.halt_reason = ""
            state.pause_entries_until_day = ""
        elif state.pause_entries_until_day and day >= state.pause_entries_until_day:
            state.pause_entries_until_day = ""
            if state.halt_reason == "consecutive_losses":
                state.halted = False
                state.halt_reason = ""
                state.consecutive_losses = 0
    state.peak_equity = max(state.peak_equity, equity)
    drawdown = 0.0 if state.peak_equity <= 0 else (state.peak_equity - equity) / state.peak_equity
    if drawdown >= limits.max_drawdown_fraction:
        state.halted = True
        state.halt_reason = "max_drawdown"
    day_loss = 0.0 if state.day_start_equity <= 0 else (state.day_start_equity - equity) / state.day_start_equity
    if day_loss >= limits.daily_loss_fraction and state.halt_reason != "max_drawdown":
        state.halted = True
        state.halt_reason = "daily_loss"
        state.pause_entries_until_day = str(int(day) + 1)
    return state


def record_closed_trade(state: RiskState, pnl: float, limits: RunLimits, timestamp_ms: int) -> RiskState:
    if pnl < 0:
        state.consecutive_losses += 1
    else:
        state.consecutive_losses = 0
    if state.consecutive_losses >= limits.max_consecutive_losses:
        state.halted = True
        state.halt_reason = "consecutive_losses"
        state.pause_entries_until_day = str(int(utc_day(timestamp_ms)) + 1)
    return state


def entries_allowed(state: RiskState, timestamp_ms: int) -> bool:
    if state.halt_reason == "max_drawdown":
        return False
    day = utc_day(timestamp_ms)
    if state.pause_entries_until_day and day < state.pause_entries_until_day:
        return False
    if state.halted and state.halt_reason in {"daily_loss", "consecutive_losses"}:
        return False
    return True
