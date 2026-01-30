from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from .mt5_client import TickData

SPREAD_LOG_PATH = Path("spread.csv")
SPREAD_HEADERS = ["timestamp", "symbol", "spread_pips"]
MAX_SPREAD_PIPS = 5.0
# GOLD/XAUUSD icin daha genis spread limiti (broker'a gore 2 pip dar kalabilir)
GOLD_SPREAD_PIPS = 10.0


def calculate_spread_pips(symbol: str, tick: TickData) -> float:
    pip_value = _pip_value(symbol)
    spread = tick.ask - tick.bid
    return spread / pip_value if pip_value else 0.0


def is_spread_allowed(spread_pips: float, max_pips: float = MAX_SPREAD_PIPS, symbol: str | None = None) -> bool:
    if symbol and symbol.upper() in {"GOLD", "XAUUSD"}:
        return spread_pips <= max(max_pips, GOLD_SPREAD_PIPS)
    return spread_pips <= max_pips


def log_spread(symbol: str, spread_pips: float, timestamp: datetime | None = None) -> None:
    SPREAD_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = SPREAD_LOG_PATH.exists()
    with SPREAD_LOG_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SPREAD_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
                "symbol": symbol,
                "spread_pips": f"{spread_pips:.2f}",
            }
        )


def _pip_value(symbol: str) -> float:
    upper = symbol.upper()
    if "JPY" in upper:
        return 0.01
    if upper in {"GOLD", "XAUUSD"}:
        return 0.1
    return 0.0001
