from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class Journal:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.fills_path = directory / "fills.jsonl"
        self.equity_path = directory / "equity.jsonl"
        self.events_path = directory / "events.jsonl"
        self.state_path = directory / "state.json"

    def _append(self, path: Path, row: dict[str, Any]) -> None:
        payload = dict(row)
        payload.setdefault("logged_at", datetime.now(timezone.utc).isoformat())
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def record_fill(self, row: dict[str, Any]) -> None:
        self._append(self.fills_path, row)

    def record_equity(self, row: dict[str, Any]) -> None:
        self._append(self.equity_path, row)

    def record_event(self, row: dict[str, Any]) -> None:
        self._append(self.events_path, row)

    def save_state(self, state: dict[str, Any]) -> None:
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.state_path)

    def load_state(self) -> dict[str, Any] | None:
        if not self.state_path.exists():
            return None
        return json.loads(self.state_path.read_text(encoding="utf-8"))


def max_drawdown(equity_points: list[float]) -> float:
    peak = None
    worst = 0.0
    for equity in equity_points:
        peak = equity if peak is None else max(peak, equity)
        if peak > 0:
            worst = max(worst, (peak - equity) / peak)
    return worst
