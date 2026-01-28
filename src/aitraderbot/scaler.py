from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCALE_LOG_PATH = Path("scaled_trades.csv")
SCALE_HEADERS = ["timestamp", "symbol", "direction", "open_price", "scale_price", "progress"]


@dataclass(frozen=True)
class ScaleDecision:
    should_scale: bool
    progress: float
    reason: str


def evaluate_scale_opportunity(open_trade: dict, current_price: float, threshold: float = 0.5) -> ScaleDecision:
    if open_trade.get("scaled"):
        return ScaleDecision(should_scale=False, progress=0.0, reason="Already scaled")
    trade_type = open_trade.get("type")
    open_price = open_trade.get("open_price")
    tp = open_trade.get("tp")
    if trade_type not in {"long", "short"}:
        return ScaleDecision(should_scale=False, progress=0.0, reason="Invalid trade type")
    if not all(isinstance(value, (int, float)) for value in (open_price, tp, current_price)):
        return ScaleDecision(should_scale=False, progress=0.0, reason="Missing price data")

    is_long = trade_type == "long"
    tp_distance = tp - open_price if is_long else open_price - tp
    if tp_distance <= 0:
        return ScaleDecision(should_scale=False, progress=0.0, reason="Invalid TP distance")

    progress = (current_price - open_price) / tp_distance if is_long else (open_price - current_price) / tp_distance
    if progress < threshold:
        return ScaleDecision(should_scale=False, progress=progress, reason="Below threshold")
    if progress < 0:
        return ScaleDecision(should_scale=False, progress=progress, reason="Price moving against")

    return ScaleDecision(should_scale=True, progress=progress, reason="Reached scale target")


def mark_scaled(open_trade: dict) -> None:
    open_trade["scaled"] = True


def log_scaled_trade(symbol: str, direction: str, open_price: float, scale_price: float, progress: float) -> None:
    SCALE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = SCALE_LOG_PATH.exists()
    with SCALE_LOG_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SCALE_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "symbol": symbol,
                "direction": direction,
                "open_price": f"{open_price:.5f}",
                "scale_price": f"{scale_price:.5f}",
                "progress": f"{progress:.2f}",
            }
        )
