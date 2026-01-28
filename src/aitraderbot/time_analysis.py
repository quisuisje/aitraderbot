from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

TRADE_HISTORY_PATH = Path("trade_history.csv")


@dataclass(frozen=True)
class HourlyTpStats:
    hour: int
    success_rate: float
    samples: int


def is_current_time_optimal_for_tp(hour: int) -> bool:
    stats = _load_hourly_stats(hour)
    if stats is None:
        return True
    if stats.samples < 5:
        return True
    return stats.success_rate >= 0.75


def get_hourly_tp_stats(hour: int) -> HourlyTpStats | None:
    return _load_hourly_stats(hour)


def _load_hourly_stats(hour: int) -> HourlyTpStats | None:
    if not TRADE_HISTORY_PATH.exists():
        return None
    try:
        with TRADE_HISTORY_PATH.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return None

    results = [
        row
        for row in rows
        if row.get("hour") == str(hour) and str(row.get("result", "")).lower() in {"tp", "sl"}
    ]
    if not results:
        return None
    tp_count = sum(1 for row in results if str(row.get("result")).lower() == "tp")
    total = len(results)
    return HourlyTpStats(hour=hour, success_rate=tp_count / total, samples=total)
