from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal


Side = Literal["long", "short"]


@dataclass(frozen=True)
class Candle:
    open_time: int
    close_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float

    @classmethod
    def from_api(cls, row: dict[str, Any]) -> "Candle":
        return cls(
            open_time=int(row["t"]),
            close_time=int(row["T"]),
            open=float(row["o"]),
            high=float(row["h"]),
            low=float(row["l"]),
            close=float(row["c"]),
            volume=float(row["v"]),
        )


@dataclass
class Position:
    side: Side
    qty: float
    entry_price: float
    entry_time: int
    stop: float
    atr_at_entry: float
    extreme: float
    trail_armed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> "Position":
        return cls(**row)


@dataclass(frozen=True)
class Signal:
    action: Literal["enter_long", "enter_short", "exit", "hold"]
    reason: str
    atr: float | None = None
    stop: float | None = None
