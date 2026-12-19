"""Frozen strategy and risk parameters. Change these only with a new backtest."""

from __future__ import annotations

from dataclasses import dataclass


COIN = "BTC"
INTERVAL = "4h"
INTERVAL_MS = 4 * 60 * 60 * 1000

# Indicator windows, all on closed 4h candles.
EMA_FAST = 50
EMA_SLOW = 200
ENTRY_LOOKBACK = 20
EXIT_LOOKBACK = 10
ATR_PERIOD = 14
ATR_FILTER_LOOKBACK = 100
ATR_FILTER_PERCENTILE = 0.90

# Stops and trailing, in ATR units measured on the signal bar.
STOP_ATR = 2.0
BREAKEVEN_ATR = 1.5
TRAIL_ATR = 2.0

# Risk. Live and dry-run start small.
LEVERAGE = 1
RISK_FRACTION = 0.005
MAX_NOTIONAL_USD = 25.0
MIN_NOTIONAL_USD = 10.0
DAILY_LOSS_FRACTION = 0.02
MAX_DRAWDOWN_FRACTION = 0.08
MAX_CONSECUTIVE_LOSSES = 3
SZ_DECIMALS = 5

# Backtest cost model. Base-tier taker fee plus a small slippage assumption.
TAKER_FEE = 0.00045
SLIPPAGE = 0.0002

# Research backtest uses a larger book so the $10 minimum does not dominate.
# The small-size replay uses the live caps.
RESEARCH_STARTING_EQUITY = 1000.0
SMALL_STARTING_EQUITY = 100.0

MAINNET_API_URL = "https://api.hyperliquid.xyz"
TESTNET_API_URL = "https://api.hyperliquid-testnet.xyz"

LIVE_CONFIRM_VALUE = "I_UNDERSTAND_LIVE_ORDERS"


@dataclass(frozen=True)
class RunLimits:
    starting_equity: float
    max_notional_usd: float
    risk_fraction: float = RISK_FRACTION
    leverage: int = LEVERAGE
    min_notional_usd: float = MIN_NOTIONAL_USD
    daily_loss_fraction: float = DAILY_LOSS_FRACTION
    max_drawdown_fraction: float = MAX_DRAWDOWN_FRACTION
    max_consecutive_losses: int = MAX_CONSECUTIVE_LOSSES
