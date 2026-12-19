"""Fully specified BTC 4h trend rules. Signals use closed candles only."""

from __future__ import annotations

from hltrend.config import (
    ATR_FILTER_LOOKBACK,
    ATR_FILTER_PERCENTILE,
    ATR_PERIOD,
    BREAKEVEN_ATR,
    EMA_FAST,
    EMA_SLOW,
    ENTRY_LOOKBACK,
    EXIT_LOOKBACK,
    STOP_ATR,
    TRAIL_ATR,
)
from hltrend.indicators import atr, ema, percentile_rank, prior_high, prior_low
from hltrend.models import Candle, Position, Signal


def _ready(index: int) -> bool:
    return index >= max(EMA_SLOW, ENTRY_LOOKBACK, ATR_PERIOD + ATR_FILTER_LOOKBACK)


def compute_features(candles: list[Candle]) -> dict[str, list[float | None]]:
    closes = [candle.close for candle in candles]
    return {
        "ema_fast": ema(closes, EMA_FAST),
        "ema_slow": ema(closes, EMA_SLOW),
        "atr": atr(candles, ATR_PERIOD),
    }


def volatility_blocked(atr_values: list[float | None], index: int) -> bool:
    current = atr_values[index]
    if current is None:
        return True
    start = index - ATR_FILTER_LOOKBACK
    if start < 0:
        return True
    window = [value for value in atr_values[start:index] if value is not None]
    if len(window) < ATR_FILTER_LOOKBACK:
        return True
    return percentile_rank(window, current) > ATR_FILTER_PERCENTILE


def initial_stop(side: str, entry: float, atr_value: float) -> float:
    if side == "long":
        return entry - STOP_ATR * atr_value
    return entry + STOP_ATR * atr_value


def update_trailing_stop(position: Position, candle: Candle) -> Position:
    """Update extreme and stop after a closed bar. The new stop applies next bar."""
    if position.side == "long":
        extreme = max(position.extreme, candle.high)
        favorable = extreme - position.entry_price
        stop = position.stop
        armed = position.trail_armed
        if favorable >= BREAKEVEN_ATR * position.atr_at_entry:
            armed = True
            stop = max(stop, position.entry_price)
        if armed:
            stop = max(stop, extreme - TRAIL_ATR * position.atr_at_entry)
        position.extreme = extreme
        position.stop = stop
        position.trail_armed = armed
        return position

    extreme = min(position.extreme, candle.low)
    favorable = position.entry_price - extreme
    stop = position.stop
    armed = position.trail_armed
    if favorable >= BREAKEVEN_ATR * position.atr_at_entry:
        armed = True
        stop = min(stop, position.entry_price)
    if armed:
        stop = min(stop, extreme + TRAIL_ATR * position.atr_at_entry)
    position.extreme = extreme
    position.stop = stop
    position.trail_armed = armed
    return position


def stop_hit(position: Position, candle: Candle) -> bool:
    if position.side == "long":
        return candle.low <= position.stop
    return candle.high >= position.stop


def stop_fill_price(position: Position, candle: Candle) -> float:
    if position.side == "long":
        if candle.open <= position.stop:
            return candle.open
        return position.stop
    if candle.open >= position.stop:
        return candle.open
    return position.stop


def signal_at(
    candles: list[Candle],
    index: int,
    position: Position | None,
    features: dict[str, list[float | None]] | None = None,
) -> Signal:
    if not _ready(index):
        return Signal("hold", "warmup")
    features = features or compute_features(candles)
    atr_value = features["atr"][index]
    fast = features["ema_fast"][index]
    slow = features["ema_slow"][index]
    if atr_value is None or fast is None or slow is None:
        return Signal("hold", "warmup")

    candle = candles[index]
    if position is not None:
        exit_low = prior_low(candles, index, EXIT_LOOKBACK)
        exit_high = prior_high(candles, index, EXIT_LOOKBACK)
        if position.side == "long" and exit_low is not None and candle.close < exit_low:
            return Signal("exit", "donchian_exit_long", atr=atr_value)
        if position.side == "short" and exit_high is not None and candle.close > exit_high:
            return Signal("exit", "donchian_exit_short", atr=atr_value)
        return Signal("hold", "in_position", atr=atr_value)

    if volatility_blocked(features["atr"], index):
        return Signal("hold", "atr_filter", atr=atr_value)

    entry_high = prior_high(candles, index, ENTRY_LOOKBACK)
    entry_low = prior_low(candles, index, ENTRY_LOOKBACK)
    if entry_high is None or entry_low is None:
        return Signal("hold", "warmup", atr=atr_value)

    if candle.close > slow and fast > slow and candle.close > entry_high:
        return Signal(
            "enter_long",
            "breakout_long",
            atr=atr_value,
            stop=initial_stop("long", candle.close, atr_value),
        )
    if candle.close < slow and fast < slow and candle.close < entry_low:
        return Signal(
            "enter_short",
            "breakout_short",
            atr=atr_value,
            stop=initial_stop("short", candle.close, atr_value),
        )
    return Signal("hold", "no_setup", atr=atr_value)
