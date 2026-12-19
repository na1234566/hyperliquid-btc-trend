"""Order placement. Dry-run never signs. Testnet and live need local env vars."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Protocol

from hltrend.config import (
    COIN,
    LIVE_CONFIRM_VALUE,
    MAINNET_API_URL,
    SLIPPAGE,
    TAKER_FEE,
    TESTNET_API_URL,
)
from hltrend.market import fetch_mid


class Broker(Protocol):
    mode: str

    def mid(self) -> float: ...

    def equity(self) -> float: ...

    def position_qty(self) -> float: ...

    def open_orders(self) -> list[dict[str, Any]]: ...

    def set_leverage(self) -> dict[str, Any] | None: ...

    def market_open(self, is_buy: bool, qty: float) -> dict[str, Any]: ...

    def market_close(self, qty: float | None = None) -> dict[str, Any]: ...

    def place_stop(self, is_buy: bool, qty: float, trigger_px: float) -> dict[str, Any]: ...

    def cancel(self, oid: int) -> dict[str, Any]: ...

    def cancel_all(self) -> list[dict[str, Any]]: ...

    def recent_fills(self) -> list[dict[str, Any]]: ...


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"missing environment variable {name}")
    return value


@dataclass
class DryRunBroker:
    """Paper broker on live public prices. It never loads a key or calls /exchange."""

    starting_equity: float
    coin: str = COIN
    base_url: str = MAINNET_API_URL
    mode: str = "dry-run"
    cash: float = 0.0
    qty: float = 0.0
    entry: float = 0.0
    orders: list[dict[str, Any]] | None = None
    fills: list[dict[str, Any]] | None = None
    next_oid: int = 1

    def __post_init__(self) -> None:
        self.cash = self.starting_equity
        self.orders = []
        self.fills = []

    def mid(self) -> float:
        return fetch_mid(self.coin, self.base_url)

    def equity(self) -> float:
        price = self.mid()
        return self.cash + self.qty * (price - self.entry)

    def position_qty(self) -> float:
        return self.qty

    def open_orders(self) -> list[dict[str, Any]]:
        return list(self.orders or [])

    def set_leverage(self) -> dict[str, Any] | None:
        return {"status": "dry-run", "leverage": 1}

    def _fill(self, is_buy: bool, qty: float, price: float, reason: str) -> dict[str, Any]:
        signed = qty if is_buy else -qty
        fee = abs(qty) * price * TAKER_FEE
        realized = 0.0
        if self.qty != 0 and (self.qty > 0) != (signed > 0):
            closed = min(abs(self.qty), abs(signed))
            direction = 1.0 if self.qty > 0 else -1.0
            realized = direction * closed * (price - self.entry)
            remaining = self.qty + signed
            if remaining == 0:
                self.qty = 0.0
                self.entry = 0.0
            elif (remaining > 0) == (self.qty > 0):
                self.qty = remaining
            else:
                self.qty = remaining
                self.entry = price
        elif self.qty == 0:
            self.qty = signed
            self.entry = price
        else:
            new_qty = self.qty + signed
            self.entry = (self.entry * abs(self.qty) + price * abs(signed)) / abs(new_qty)
            self.qty = new_qty
        self.cash += realized - fee
        fill = {
            "mode": self.mode,
            "coin": self.coin,
            "side": "buy" if is_buy else "sell",
            "qty": qty,
            "price": price,
            "fee": fee,
            "realized_pnl": realized,
            "reason": reason,
        }
        assert self.fills is not None
        self.fills.append(fill)
        return {"status": "dry-run", "fill": fill}

    def market_open(self, is_buy: bool, qty: float) -> dict[str, Any]:
        price = self.mid() * (1.0 + SLIPPAGE if is_buy else 1.0 - SLIPPAGE)
        return self._fill(is_buy, qty, price, "market_open")

    def market_close(self, qty: float | None = None) -> dict[str, Any]:
        if self.qty == 0:
            return {"status": "dry-run", "fill": None}
        close_qty = abs(self.qty) if qty is None else qty
        is_buy = self.qty < 0
        price = self.mid() * (1.0 + SLIPPAGE if is_buy else 1.0 - SLIPPAGE)
        return self._fill(is_buy, close_qty, price, "market_close")

    def place_stop(self, is_buy: bool, qty: float, trigger_px: float) -> dict[str, Any]:
        oid = self.next_oid
        self.next_oid += 1
        order = {
            "oid": oid,
            "coin": self.coin,
            "is_buy": is_buy,
            "qty": qty,
            "trigger_px": trigger_px,
            "reduce_only": True,
            "type": "stop",
        }
        assert self.orders is not None
        self.orders.append(order)
        return {"status": "dry-run", "resting": {"oid": oid}}

    def cancel(self, oid: int) -> dict[str, Any]:
        assert self.orders is not None
        self.orders = [order for order in self.orders if order["oid"] != oid]
        return {"status": "dry-run", "cancelled": oid}

    def cancel_all(self) -> list[dict[str, Any]]:
        results = [self.cancel(order["oid"]) for order in list(self.open_orders())]
        return results

    def recent_fills(self) -> list[dict[str, Any]]:
        return list(self.fills or [])

    def maybe_trigger_stops(self) -> list[dict[str, Any]]:
        """Fill resting dry-run stops if the live mid has crossed them."""
        price = self.mid()
        triggered: list[dict[str, Any]] = []
        for order in list(self.open_orders()):
            hit = price <= order["trigger_px"] if not order["is_buy"] else price >= order["trigger_px"]
            if not hit or self.qty == 0:
                continue
            self.cancel(order["oid"])
            triggered.append(self.market_close())
        return triggered


class SdkBroker:
    """Signed broker. Constructed only for testnet or explicitly confirmed live mode."""

    def __init__(self, mode: str, base_url: str, account_address: str, secret_key: str) -> None:
        from eth_account import Account
        from hyperliquid.exchange import Exchange
        from hyperliquid.info import Info

        self.mode = mode
        self.base_url = base_url
        self.account_address = account_address
        wallet = Account.from_key(secret_key)
        self.info = Info(base_url, skip_ws=True)
        self.exchange = Exchange(wallet, base_url, account_address=account_address)

    def mid(self) -> float:
        return float(self.info.all_mids()[COIN])

    def _user_state(self) -> dict[str, Any]:
        return self.info.user_state(self.account_address)

    def equity(self) -> float:
        summary = self._user_state()["marginSummary"]
        return float(summary["accountValue"])

    def position_qty(self) -> float:
        for item in self._user_state().get("assetPositions", []):
            position = item["position"]
            if position["coin"] == COIN:
                return float(position["szi"])
        return 0.0

    def open_orders(self) -> list[dict[str, Any]]:
        return [order for order in self.info.open_orders(self.account_address) if order.get("coin") == COIN]

    def set_leverage(self) -> dict[str, Any] | None:
        return self.exchange.update_leverage(1, COIN, is_cross=False)

    def market_open(self, is_buy: bool, qty: float) -> dict[str, Any]:
        return self.exchange.market_open(COIN, is_buy, qty, None, 0.01)

    def market_close(self, qty: float | None = None) -> dict[str, Any]:
        return self.exchange.market_close(COIN, sz=qty, slippage=0.01)

    def place_stop(self, is_buy: bool, qty: float, trigger_px: float) -> dict[str, Any]:
        # Aggressive limit through the trigger so the stop can fill as a marketable order.
        limit_px = trigger_px * (1.01 if is_buy else 0.99)
        order_type = {"trigger": {"triggerPx": trigger_px, "isMarket": True, "tpsl": "sl"}}
        return self.exchange.order(COIN, is_buy, qty, limit_px, order_type, reduce_only=True)

    def cancel(self, oid: int) -> dict[str, Any]:
        return self.exchange.cancel(COIN, oid)

    def cancel_all(self) -> list[dict[str, Any]]:
        results = []
        for order in self.open_orders():
            results.append(self.cancel(int(order["oid"])))
        return results

    def recent_fills(self) -> list[dict[str, Any]]:
        return list(self.info.user_fills(self.account_address))


def build_broker(mode: str, starting_equity: float, live_flag: bool) -> Broker:
    if mode == "dry-run":
        if live_flag:
            raise RuntimeError("dry-run refuses --live")
        return DryRunBroker(starting_equity=starting_equity)

    if mode == "testnet":
        if live_flag:
            raise RuntimeError("testnet refuses --live")
        address = _require_env("HL_ACCOUNT_ADDRESS")
        secret = _require_env("HL_SECRET_KEY")
        return SdkBroker("testnet", TESTNET_API_URL, address, secret)

    if mode == "live":
        if not live_flag:
            raise RuntimeError("live mode requires the explicit --live flag")
        confirm = os.environ.get("HL_LIVE_CONFIRM", "").strip()
        if confirm != LIVE_CONFIRM_VALUE:
            raise RuntimeError(
                "live mode requires HL_LIVE_CONFIRM="
                + LIVE_CONFIRM_VALUE
                + " in the local environment"
            )
        address = _require_env("HL_ACCOUNT_ADDRESS")
        secret = _require_env("HL_SECRET_KEY")
        return SdkBroker("live", MAINNET_API_URL, address, secret)

    raise RuntimeError(f"unknown mode {mode}")
