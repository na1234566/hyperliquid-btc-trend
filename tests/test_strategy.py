from hltrend.models import Candle
from hltrend.strategy import compute_features, signal_at, update_trailing_stop
from hltrend.models import Position


def _candle(i: int, close: float, high: float | None = None, low: float | None = None) -> Candle:
    high = close + 10 if high is None else high
    low = close - 10 if low is None else low
    open_time = i * 14_400_000
    return Candle(open_time, open_time + 14_399_999, close, high, low, close, 1.0)


def test_breakout_long_requires_trend_and_channel():
    candles = [_candle(i, 100 + i * 0.2) for i in range(260)]
    # Break the prior 20-bar high without a volatility spike that the ATR filter would reject.
    prior_high = max(candle.high for candle in candles[-21:-1])
    close = prior_high + 1.0
    candles[-1] = _candle(259, close, high=close + 0.5, low=close - 0.5)
    features = compute_features(candles)
    signal = signal_at(candles, len(candles) - 1, None, features)
    assert signal.action == "enter_long", signal
    assert signal.stop is not None and signal.stop < candles[-1].close


def test_trailing_stop_moves_to_breakeven_then_trails():
    position = Position(
        side="long",
        qty=0.001,
        entry_price=100.0,
        entry_time=0,
        stop=96.0,
        atr_at_entry=2.0,
        extreme=100.0,
    )
    update_trailing_stop(position, _candle(1, 103.5, high=103.5, low=102.0))
    assert position.trail_armed is True
    assert position.stop >= 100.0
    update_trailing_stop(position, _candle(2, 108.0, high=108.0, low=106.0))
    assert position.stop >= 108.0 - 4.0
