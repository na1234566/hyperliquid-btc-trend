from __future__ import annotations

from hltrend.models import Candle


def ema(values: list[float], period: int) -> list[float | None]:
    if period <= 0:
        raise ValueError("period must be positive")
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    alpha = 2.0 / (period + 1)
    prev = seed
    for i in range(period, len(values)):
        prev = alpha * values[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def true_range(candles: list[Candle]) -> list[float]:
    ranges: list[float] = []
    for i, candle in enumerate(candles):
        if i == 0:
            ranges.append(candle.high - candle.low)
            continue
        prev_close = candles[i - 1].close
        ranges.append(
            max(
                candle.high - candle.low,
                abs(candle.high - prev_close),
                abs(candle.low - prev_close),
            )
        )
    return ranges


def atr(candles: list[Candle], period: int) -> list[float | None]:
    ranges = true_range(candles)
    out: list[float | None] = [None] * len(candles)
    if len(candles) < period:
        return out
    seed = sum(ranges[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(candles)):
        prev = (prev * (period - 1) + ranges[i]) / period
        out[i] = prev
    return out


def prior_high(candles: list[Candle], index: int, lookback: int) -> float | None:
    if index < lookback:
        return None
    window = candles[index - lookback : index]
    return max(candle.high for candle in window)


def prior_low(candles: list[Candle], index: int, lookback: int) -> float | None:
    if index < lookback:
        return None
    window = candles[index - lookback : index]
    return min(candle.low for candle in window)


def percentile_rank(values: list[float], current: float) -> float:
    """Fraction of values less than or equal to current. Empty input returns 0."""
    if not values:
        return 0.0
    return sum(1 for value in values if value <= current) / len(values)
