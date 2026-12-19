from hltrend.config import RunLimits
from hltrend.risk import RiskState, entries_allowed, mark_equity, position_size, record_closed_trade


LIMITS = RunLimits(starting_equity=100.0, max_notional_usd=25.0)


def test_position_size_respects_small_notional_cap():
    qty = position_size(100.0, entry=50_000.0, stop=49_000.0, limits=LIMITS)
    assert qty > 0
    assert qty * 50_000.0 <= 25.0 + 1e-6
    assert qty * 50_000.0 >= 10.0


def test_position_size_skips_below_exchange_minimum():
    qty = position_size(100.0, entry=50_000.0, stop=10_000.0, limits=LIMITS)
    # Risk budget is $0.50 over a $40,000 stop, so notional is tiny and skipped.
    assert qty == 0.0


def test_drawdown_halt_blocks_entries():
    state = RiskState(peak_equity=100.0, day_start_equity=100.0, day_id="1")
    mark_equity(state, 91.0, 86_400_000, LIMITS)
    assert state.halt_reason == "max_drawdown"
    assert entries_allowed(state, 86_400_000) is False


def test_three_losses_pause_until_next_day():
    state = RiskState(peak_equity=100.0, day_start_equity=100.0, day_id="10")
    for _ in range(3):
        record_closed_trade(state, -1.0, LIMITS, 10 * 86_400_000)
    assert entries_allowed(state, 10 * 86_400_000) is False
    mark_equity(state, 97.0, 11 * 86_400_000, LIMITS)
    assert entries_allowed(state, 11 * 86_400_000) is True
