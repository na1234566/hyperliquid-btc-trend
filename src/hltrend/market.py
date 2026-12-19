"""Read-only Hyperliquid market data. This module never signs or sends orders."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from hltrend.config import COIN, INTERVAL, INTERVAL_MS, MAINNET_API_URL
from hltrend.models import Candle


def post_info(base_url: str, payload: dict[str, Any], timeout: float = 30.0) -> Any:
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        base_url.rstrip("/") + "/info",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(f"Hyperliquid info HTTP {exc.code}: {detail}") from exc


def fetch_candles(
    coin: str = COIN,
    interval: str = INTERVAL,
    base_url: str = MAINNET_API_URL,
    lookback_bars: int = 5000,
    now_ms: int | None = None,
) -> list[Candle]:
    """Return closed candles only. The still-forming bar is dropped."""
    end_ms = int(time.time() * 1000) if now_ms is None else now_ms
    start_ms = end_ms - lookback_bars * INTERVAL_MS
    raw = post_info(
        base_url,
        {
            "type": "candleSnapshot",
            "req": {
                "coin": coin,
                "interval": interval,
                "startTime": start_ms,
                "endTime": end_ms,
            },
        },
    )
    if not isinstance(raw, list):
        raise RuntimeError(f"unexpected candle response: {raw!r}")
    candles = [Candle.from_api(row) for row in raw]
    candles.sort(key=lambda candle: candle.open_time)
    return [candle for candle in candles if candle.close_time < end_ms]


def fetch_mid(coin: str = COIN, base_url: str = MAINNET_API_URL) -> float:
    mids = post_info(base_url, {"type": "allMids"})
    if coin not in mids:
        raise RuntimeError(f"mid price missing for {coin}")
    return float(mids[coin])


def fetch_btc_sz_decimals(base_url: str = MAINNET_API_URL) -> int:
    meta = post_info(base_url, {"type": "meta"})
    for asset in meta.get("universe", []):
        if asset.get("name") == COIN:
            return int(asset["szDecimals"])
    raise RuntimeError("BTC perpetual missing from Hyperliquid meta")
